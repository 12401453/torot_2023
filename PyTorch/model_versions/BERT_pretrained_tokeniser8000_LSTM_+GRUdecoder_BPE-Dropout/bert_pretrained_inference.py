# %%

import torch
import bisect
# import numpy as np
# from numpy.dtypes import StringDType
import csv
from random import randrange
import subprocess
import mmap
import matplotlib.pyplot as plt
import sys

# %%
#!pip install colorama
from colorama import Fore, Style
#from google.colab import drive
#drive.mount('/content/drive')

# %%
#%cd /content/drive/MyDrive/PyTorch/Tokenisation/padunk/model_versions/tokeniser2000_windowsize96_LSTM+GRUdecoder

# %%
sys.path.append("../../BERT_style_pretraining")

# %%
import bpe_tokeniser

# %%
tokeniser = bpe_tokeniser.Tokeniser("../../orthography_cleaning/merge_rules.csv", 8000)

# %%
batch_size = 32
transformer_window_length = 96
token_vocabulary_size = 8043
transformer_stride = transformer_window_length//2
token_embedding_dim=256
char_vocab_size=43 #this includes <wb> which is I believe only used for token-level stuff so may be wrong
lstm_max_word_length=32

# %%
def removeOOVChars(word):
    cleaned_word = "";
    for char in word:
        if char not in char_dict_reversed:
            cleaned_word += "<unk>"
        else:
            cleaned_word += char

    return cleaned_word

# %%
def chatGPTCompressLengthsTensor(x):
    # x.shape: (batch_size, seq_len)
    B, L = x.shape
    idx = torch.arange(L, device=x.device).expand(B, L)

    # Identify where each run of identical numbers starts
    starts = torch.ones_like(x, dtype=torch.bool)
    starts[:, 1:] = x[:, 1:] != x[:, :-1]

    # Find the starting index of the run for each element
    run_starts = torch.where(starts, idx, 0).cummax(dim=1).values

    # Position within each run (1-indexed)
    pos = idx - run_starts + 1

    # Keep every n-th occurrence of the number n
    keep = (pos % x.clamp_min(1) == 0) & (x > 0)

    # Compute new indices for retained elements
    new_idx = keep.long().cumsum(dim=1) - 1

    # Shift retained elements to the left
    out = torch.zeros_like(x)
    batch_idx = torch.arange(B, device=x.device)[:, None].expand(B, L)
    out[batch_idx[keep], new_idx[keep]] = x[keep]

    return out

# %%
def splitTensorIntoStridedWindows(per_text_tokens_tensor, window_length, stride):
    tensor_length = per_text_tokens_tensor.numel()
    padding_needed = (stride - (tensor_length - window_length)%stride)%stride

    return torch.nn.functional.pad(per_text_tokens_tensor, (0, padding_needed), value=0).unfold(0, window_length, stride)

# %%
def padTokensTensor(tokens_tensor, window_length, stride):
    #we use this before calling .unfold() to split a text's tokens into windows, because .unfold will just ignore stuff on the end if it doesn't fill up a window
    tensor_length = tokens_tensor.numel()
    padding_needed = (stride - (tensor_length - window_length)%stride)%stride
    return torch.nn.functional.pad(tokens_tensor, (0, padding_needed), value=0)

# %%
def getTokenisedWindows(words_list, text_wordoffsets, bpe_dropout_probability=0.1):
    flat_token_ids, word_tokenoffsets = tokeniser.tokenise(words_list, bpe_dropout_probability)

    tokens_tensor = torch.from_numpy(flat_token_ids).long()
    text_tokenoffsets = torch.from_numpy(word_tokenoffsets)[text_wordoffsets]

    
    per_text_tokens_splits = tokens_tensor.tensor_split(text_tokenoffsets[1:])
    per_text_word_tk_offset_splits = torch.from_numpy(word_tokenoffsets).tensor_split(text_wordoffsets[1:]) #this gives a tensor holding for each text a list of indexes into the original flat token-tensor pointing to the start of each word. In order to make it reflect the indices of each start-word token in each new per-text token-tensor, we need to subtract the first value from all subsequent values so each list starts at 0



    batched_texts = []
    batched_token_window_loss_masks = []
    batched_token_window_word_lengths = []
    batched_global_word_ids = []
    batched_context_scores = [] #not used or needed for training
    for i in range(len(per_text_tokens_splits)):

        text_tokens = per_text_tokens_splits[i]
        text_word_tkoffsets = per_text_word_tk_offset_splits[i] - per_text_word_tk_offset_splits[i][0]
        is_word_start = text_tokens.new_zeros(len(text_tokens), dtype=torch.int64) #create new zero tensor same length as tokens tensor

        is_word_start[text_word_tkoffsets] = 1  #set all the indices of this zero-tensor to one where they correspond to the word-start token-offsets

        token_word_ids = is_word_start.cumsum(0) - 1 #cumsum literally just repeats the called-on tensor but each element it adds is the cumulative sum of all the previous elements, this means everytime we hit a 1, i.e. a word-start position, we increment the counter and so get a word-label for each token in the token-tensor. Needs substracting 1 from everything to preserve 0-based indexing.

        global_word_ids = token_word_ids + text_wordoffsets[i]
        global_word_id_windows = padTokensTensor(global_word_ids, transformer_window_length, transformer_stride).unfold(0, transformer_window_length, transformer_stride)

        token_word_starts = padTokensTensor(text_word_tkoffsets[token_word_ids], transformer_window_length, transformer_stride).unfold(0, transformer_window_length, transformer_stride) #word_tkoffsets tensor is shorter than the token-list-length token_word_ids, so this just repeats the token-list-startoffset values for each token of the word it corresponds to

        token_word_ends = padTokensTensor((torch.cat([text_word_tkoffsets[1:], token_word_starts.new_tensor([len(text_tokens)])])[token_word_ids] - 1), transformer_window_length, transformer_stride).unfold(0, transformer_window_length, transformer_stride) #since we create this initially just by shifting the token_word_offsets rightwards, it is an EXLUSIVE end, i.e. a pointer to the one-off the end of the word. that's why it's final value is len() of the tokens-list, so we subtract 1 from it to make it actually contain the positions of the end-token of each word

        num_windows = token_word_starts.shape[0]

        per_text_token_windows = padTokensTensor(text_tokens, transformer_window_length, transformer_stride).unfold(0, transformer_window_length, transformer_stride) #(B, 96)

         ###NOT USED IN TRAINING BECAUSE WE NEVER NEED TO COLLAPSE PREDICTIONS ACROSS TWO WINDOWS###
        current = global_word_id_windows.unsqueeze(-1)  # (B, W, 1)
        other = global_word_id_windows.unsqueeze(1)     # (B, 1, W)

        non_pad_tokens = per_text_token_windows.unsqueeze(1) != 0 #(B, 1, 96)

        left_context = ((other < current) & non_pad_tokens).sum(dim=-1) #(B, W, W).sum(dim=-1) => (B, W)
        right_context = ((other > current) & non_pad_tokens).sum(dim=-1) #(B, W, W).sum(dim=-1) => (B, W)

        min_context = torch.minimum(left_context, right_context)
        total_context = left_context + right_context
        context_scores = 1 + min_context + 0.01*total_context

        min_window_starts = (torch.arange(num_windows, device=text_tokens.device)*transformer_stride).unsqueeze(1)
        max_window_ends = min_window_starts + transformer_window_length - 1 #recall we are doing inclusive-ends

        per_text_token_windows_loss_masks = ((token_word_ends <= max_window_ends) & (token_word_starts >= min_window_starts)) & per_text_token_windows.bool() #we get rid of all tokens whose words begin in the previous window or end in the following window, and then we bitwise-AND it with the padded token-windows to ensure that <pad> tokens remain 0

        global_word_id_windows = global_word_id_windows.masked_fill(~per_text_token_windows_loss_masks, -1)
        batched_global_word_ids.append(global_word_id_windows)

        context_scores = context_scores.masked_fill(global_word_id_windows == -1, 0) #zero-out padding tokens which get nonsense scores
        batched_context_scores.append(context_scores)

        token_word_lengths = (token_word_ends - token_word_starts + 1) * per_text_token_windows_loss_masks #the boolean tensor is treated as 1s and 0s for multiplying so this works to zero-out the token-lengths where the mask has False
        chatGPT_compressed_token_word_lengths = chatGPTCompressLengthsTensor(token_word_lengths)

        batched_texts.append(per_text_token_windows)
        batched_token_window_loss_masks.append(per_text_token_windows_loss_masks)
        batched_token_window_word_lengths.append(chatGPT_compressed_token_word_lengths)


    return torch.cat(batched_texts, dim=0), torch.cat(batched_token_window_loss_masks, dim=0), torch.cat(batched_token_window_word_lengths, dim=0), torch.cat(batched_global_word_ids, dim=0), torch.cat(batched_context_scores, dim=0)

# %%
def getCharLSTMWindowsDataVectorised(token_windows: torch.Tensor, token_loss_masks: torch.Tensor, token_window_word_lengths: torch.Tensor, global_word_id_windows, pos_tensor=None, morph_tag_tensors=None):
    word_lengths_mask = token_window_word_lengths.bool() #(B, 96)

    chars_unmasked = token_char_ids_tensor[token_windows] #(8043, 32)[(B, 96)] =>  (B, 96, 32) #this includes the chars for non-complete or overlapping tokens that are masked out with zero in the below char_lengths tensor
    char_lengths = token_char_lengths_tensor[token_windows].masked_fill(~token_loss_masks, 0) #(8043)[(B, 96)] => (B, 96) #this can have 0s in the middle of it when the BPE-dropout tokeniser has decided to tokenise the preceding <wb> character independently, and since we assign this a length of zero it should not contribute to the characters written into the LSTM window

    lstm_windows = torch.zeros_like(chars_unmasked)
   
    word_end_indexes = token_window_word_lengths.cumsum(dim=1)
    word_start_indexes = word_end_indexes - token_window_word_lengths #(B, 96)
    valid_token_positions = token_loss_masks.cumsum(dim=1) - 1

    belongs_to_word =  (valid_token_positions.unsqueeze(-1) >= word_start_indexes.unsqueeze(-2)) & (valid_token_positions.unsqueeze(-1) < word_end_indexes.unsqueeze(-2)) #(B, 96, 96), with exactly one True in the last dimension whose position in the 96-length array is equal to the word-position in the target lstm_windows tensor where that token belongs
    token_word_positions = belongs_to_word.to(torch.int64).argmax(dim=-1).masked_fill(~token_loss_masks, -1) #(B, 96), with -1 to denote invalid tokens

    token_char_ends = char_lengths.cumsum(dim=-1)
    token_char_starts = token_char_ends - char_lengths

    new_word_positions = torch.zeros_like(token_word_positions, dtype=torch.bool)

    new_word_positions[:, 1:] = (token_word_positions[:, 1:] != token_word_positions[:, :-1]) & (token_word_positions[:, 1:] != -1) #this is comparing the token_word_positions within each window with their adjacent values to see if it has changed, in which case it marks the start of a new word and is assigned True
    new_word_positions[:, 0] = token_word_positions[:, 0] != -1 #this handles the start of the window which has no preceding value to compare against; it has to mark the start of a new word unless it is masked out by the token_loss_mask (i.e. where != -1)


    batch_indices, token_indices = torch.nonzero(new_word_positions, as_tuple=True)

    if pos_tensor is not None:
        pos_windows = torch.zeros_like(token_window_word_lengths, dtype=torch.int64) #(B, 96)
        pos_windows[batch_indices, token_word_positions[batch_indices, token_indices]] = pos_tensor[global_word_id_windows[batch_indices, token_indices]]
    
        morph_tag_windows = torch.zeros(*token_window_word_lengths.shape, 10, dtype=torch.int64, device=token_window_word_lengths.device) #(B, 96, 10)
        morph_tag_windows[batch_indices, token_word_positions[batch_indices, token_indices]] = morph_tag_tensors[global_word_id_windows[batch_indices, token_indices]]

    ###################################################################################################################################
    #####This is mostly stolen from ChatGPT without me properly understanding it
    word_charidx_starts, _ = (token_char_starts * new_word_positions).cummax(dim=-1)
    word_char_offsets = token_char_starts - word_charidx_starts

    batch_no, window_pos, char_pos = torch.nonzero(torch.arange(32, device=char_lengths.device) < char_lengths.unsqueeze(-1), as_tuple=True)

    lstm_windows[batch_no, token_word_positions[batch_no, window_pos], word_char_offsets[batch_no, window_pos] + char_pos] = chars_unmasked[batch_no, window_pos, char_pos] #(B, 96, 32)
    #######################################################################################################

    lstm_word_masks = (lstm_windows != 0).any(dim=-1) #(B, 96), with false for rows on the end of the LSTM window that contain all zeros
    lstm_word_lengths = lstm_windows.bool().cumsum(dim=-1).max(dim=-1).values #(B, 96) holds the num of chars of each word in the lstm_windows, padded with zeros at the end
    lstm_windows_num_words = lstm_word_masks.long().cumsum(dim=-1).max(dim=-1).values #(B), a 1-d tensor holding the number of words in each window

    return lstm_windows, lstm_word_masks, lstm_word_lengths, lstm_windows_num_words, new_word_positions, token_word_positions

# %%
def getPOSandMorphTagWindows(token_window_word_lengths, new_word_positions, token_word_positions, global_word_id_windows, pos_tensor, morph_tag_tensors):
    batch_indices, token_indices = torch.nonzero(new_word_positions, as_tuple=True)
    
    pos_windows = torch.zeros_like(token_window_word_lengths, dtype=pos_tensor.dtype) #(B, 96)
    pos_windows[batch_indices, token_word_positions[batch_indices, token_indices]] = pos_tensor[global_word_id_windows[batch_indices, token_indices]]

    morph_tag_windows = torch.zeros(*token_window_word_lengths.shape, 10, dtype=morph_tag_tensors.dtype, device=token_window_word_lengths.device) #(B, 96, 10)
    morph_tag_windows[batch_indices, token_word_positions[batch_indices, token_indices]] = morph_tag_tensors[global_word_id_windows[batch_indices, token_indices]]

    return pos_windows, morph_tag_windows
    

# %%
def getNetworkInferenceInput(words_list, text_wordoffsets):
    bpe_dropout_probability = 0.0

    token_windows, token_loss_masks, token_window_word_lengths, global_word_id_windows, context_scores = getTokenisedWindows(words_list, text_wordoffsets, bpe_dropout_probability)
    lstm_windows, lstm_word_masks, lstm_word_lengths, lstm_windows_num_words, _, _ = getCharLSTMWindowsDataVectorised(token_windows, token_loss_masks, token_window_word_lengths, global_word_id_windows)

    return token_windows, token_loss_masks, token_window_word_lengths, lstm_windows, lstm_word_masks, lstm_word_lengths, lstm_windows_num_words, global_word_id_windows, context_scores
    

# %%
"""token_windows,
token_window_loss_masks, == These are just tensors that have TRUE for every token that is part of a full word and FALSE for part-word tokens at the ends of windows; it is needed for when we pool the Transformer's token-states into whole-word states
token_window_word_lengths, == tensor for each window of same length (96) that holds the token-lengths of every non-masked-out full word in that window, starting from the 0th index and padded with zeros at the end
lstm_windows, #(B, 96, 32)
lstm_word_masks, #for single-windows it was just lstm_word_mask = (lstm_window_tensor != 0).any(dim=1), for whole batch maybe the same (dim=1)
lstm_word_lengths, #this gets passed to torch.nn.utils.rnn.pack_padded_sequence() as a flattened list of the lengths of every word in the batch, so I'm changing the way this works from previously to make it a single tensor with zero-padding the same shape as the lstm_word_masks, then I'll flatten it within forward() 
lstm_windows_num_words,
pos_window_tensors,
morph_tag_window_tensors"""

# %%
def countLines (file_path) -> int:
  line_count = 0
  with open(file_path, "r") as python_filehandle:
    with mmap.mmap(python_filehandle.fileno(), length=0, access=mmap.ACCESS_READ) as mmap_filehandle:
        while mmap_filehandle.readline():
            line_count += 1

  return line_count

# %%
def stringifyTokensTensor(tokens_tensor, token_boundaries=False) -> str:
    token_separator = "" if token_boundaries == False else "|"
    return token_separator.join(tokens_dict[tokno].replace("<wb>", " ") for tokno in tokens_tensor.tolist()).strip()

# %%
def stringifyPosTensor(pos_tensor) -> str:
    return " ".join(pos_dict[pos_code] for pos_code in pos_tensor.tolist()).strip()

# %%
def stringifySinglePos(single_pos_code) -> str:
    return pos_dict[single_pos_code]

# %%
def stringifySingleMorphTag(single_morph_tag_tensor) -> str:
    tag_str = ""
    for j in range(10):
        tag_str += morph_slots_dicts[j][single_morph_tag_tensor[j].item()]
    return tag_str

# %%
def stringifyMorphTagsTensor(morph_tags_tensor, array=False) -> str:

    tags = []
    tags_str = ""
    for i in range(morph_tags_tensor.shape[0]):
        tag_str = ""
        for j in range(10):
            tag_str += morph_slots_dicts[j][morph_tags_tensor[i][j].item()]
        tags.append(tag_str)
        tags_str += "|"+tag_str
    
    return tags if array==True else tags_str[1:]
        

# %%
def stringifyLSTMWindowEntry(char_tensor):
    word_str = ""
    for char_code in char_tensor.tolist():
        if char_code == 0:
            break
        word_str += char_dict[char_code]
    return word_str

# %%
def stringifyLSTMWindow(lstm_window):
    text_str = ""
    for char_tensor in lstm_window:
        word_str = ""
        for char_code in char_tensor.tolist():
            if char_code == 0:
                break
            word_str += char_dict[char_code]
        text_str += word_str + " "
    return text_str.strip()

# %%
def sortedListFind(sorted_list, sought_after_value) -> int:
    'Locate the leftmost value exactly equal to x'
    i = bisect.bisect_left(sorted_list, sought_after_value)
    if i != len(sorted_list) and sorted_list[i] == sought_after_value:
        return i
    else:
        return -1

# %%
pos_dict = {}
pos_dict_reversed = {}
for row in csv.DictReader(open("../../torot_pos.csv", "r"), delimiter="|"):
    pos_tag = row["pos_tag"]
    pos_tag_id = int(row["pos_tag_id"])
    pos_dict[pos_tag_id] = pos_tag
    pos_dict_reversed[pos_tag] = pos_tag_id

# %%
morph_slots_dicts = []
morph_slots_reverse_dicts = []
for row in csv.DictReader(open("../../torot_morphtags.csv", "r"), delimiter="|"):
    field_name = row["field_name"]
    field_values = row["field_values"]
    morph_slots_dict = {0: "-"}
    morph_slots_reverse_dict = {"-": 0}
    i = 1
    for value in field_values.split(";"):
        morph_slots_dict[i] = value
        morph_slots_reverse_dict[value] = i
        i += 1
    morph_slots_dicts.append(morph_slots_dict)
    morph_slots_reverse_dicts.append(morph_slots_reverse_dict)

# %%
tokens_dict = {}
tokens_dict_reversed = {}
char_dict = {}
char_dict_reversed = {}
with open("../../orthography_cleaning/bpe_token_indices.csv", "r") as bpe_token_indices_file:
    with mmap.mmap(bpe_token_indices_file.fileno(), length=0, access=mmap.ACCESS_READ) as mmap_bpe_file:
        line_no = 0
        for bin_line in iter(mmap_bpe_file.readline, b""):
            line = bin_line.decode("utf-8").strip()
            split_line = line.split(",")
            tokens_dict[int(split_line[0])] = split_line[1].strip()
            tokens_dict_reversed[split_line[1]] = int(split_line[0])
            if line_no < char_vocab_size:
                char_dict[int(split_line[0])] = split_line[1].strip()
                char_dict_reversed[split_line[1]] = int(split_line[0])
            line_no += 1
            if line_no == token_vocabulary_size:
                break

# %%
#token_char_id_map = dict(zip(list(tokens_dict)[:char_vocab_size], list(tokens_dict)[:char_vocab_size]))
token_char_id_map = {token_id: [token_id] for token_id in list(tokens_dict)[:char_vocab_size]}
char_dict_reversed["ғ"] = 0 # <pad>
char_dict_reversed["¬"] = 1 # <unk>
char_dict_reversed["ұ"] = 2 # <MASK>

token_char_ids_tensor = torch.zeros((token_vocabulary_size, lstm_max_word_length), dtype=torch.int64)
token_char_lengths_tensor = torch.zeros(token_vocabulary_size, dtype=torch.int64)

for token_id in list(tokens_dict):#[char_vocab_size:]:
    token_char_ids = []
    stringified_token = tokens_dict[token_id]
    stringified_token = stringified_token.replace("<pad>", "ғ").replace("<unk>", "¬").replace("<MASK>", "ұ").replace("<wb>", "")[:lstm_max_word_length]
    for char in stringified_token:
        token_char_ids.append(char_dict_reversed[char])
    token_char_id_map[token_id] = token_char_ids

    token_char_ids_tensor[token_id, :len(token_char_ids)] = torch.tensor(token_char_ids, dtype=torch.int64)
    token_char_lengths_tensor[token_id] = len(token_char_ids)

del char_dict_reversed["ғ"]
del char_dict_reversed["¬"]
del char_dict_reversed["ұ"]

# %%
deep_clean_map = [
    ("sic" , ""),
    ("Ꙍ" , "о"),
    ("•" , ""),

    ("0" , ""),
    ("1" , ""),
    ("2" , ""),
    ("3" , ""),
    ("4" , ""),
    ("5" , ""),
    ("6" , ""),
    ("7" , ""),
    ("8" , ""),
    ("9" , ""),

    ("∽", ""),
    ("∼", ""),
    ('⩫', ""),
    ('̛', ""),

    ("∻", ""),
    ("◦", ""),
    (";", ""),
    ("^", ""),
    ('⸱' , ""),
    ("⸱" , ""),
    (',', ""),
    ('⁘', ''),
    ('Ꙅ', 'ꙅ'),
    ('ꙅ', "ѕ"), #apparently this is a reversed /dz/ but fucked if I know
    ('ꙍ' , "о"),
    ('­' , ""),
    ('ⷶ' , "а"),
    ('¬' , ""),
    ('ⷲ' , "ш"),
    ('ⷨ' , "м"),
    ('ꙸ' , "ъ"),
    ('ꙷ' , "у"),
    ('ⷽ' , "ѧ"),
    ('ⷤ' , "ж"),
    ('' , ""),
    ('ⷳ' , "щ"),
    ('ⷴ' , "ѳ"),
    ('ᴤ', "ѕ"),
    ('͠' , "҃"), #long curvey titlo used in yagichev_zlatoust
    ("⁖" , ""),
    ('ⷷ' , "е"),
    ('ꚟ', 'ѥ'),
    ('ꙻ', "ѡ"),
    ('̋' , ""),
    ('ⷺ' , "ѣ"),
    ('꙼' , ""),
    ('́' , ""),
    ('ⷹ' , "ꙋ"),
    ('ⷥ', "з"),
    ("ꚞ", "ф"),
    ('ⷻ', 'ю'),
    ('ⷼ', 'ꙗ'),
    ('ꙺ', 'ь'),
    ('ꙶ', 'ї'),
    ('ꙹ', 'ы'),
    ('ꙛ' , "ѫ"),
    ('ⷾ' , "ѫ"),
    ("ⷿ", "ѭ"),
    ("ꙴ", "є"),
    ("ˢ", "ѕ"),
    ('Ѻ' , "о"),
    ('ꙕ' , "ю"),
    ("k" , "к"), #only occurs in kratuk_zlatostruy kенодохиѥ so I don't know what it should be replaced with
    ('<' , ""),

    ("꙽" , ""),
    ("j" , "і"),
    ("\uF002" , ""),
    ("\uF102" , ""),
    ("$" , ""), #these four are characters which I may or may not use to indicate supralinears in the database
    ("@" , ""),
    ("—" , ""),
    ("·" , ""),
    ("̇" , ""),
    ("\u0308" , ""),
    ("Ѿ" , "от"),
    ("ѿ" , "от"),
    ("оⷮ" , "от"),
    ("⁛" , ""),
    ("῾" , ""),
    ("᾽" , ""),
    ("̅" , ""),
    ("̄" , ""),
    ("̀" , ""),
    (">" , ""),
    ("/" , ""),
    ("\\", ""),
    ("\"" , ""),


    ("∞", ""),
    ("҇", ""),
    ("ⱑ", "ѧ"), #use in Savvina Kniga and some other places for post-consonantal front-nasal
    ("ꙵ", ""),
    ("ꙩ", "о"),
    ("꠸", ""),
    ("~", ""),
    ('⃓', ""), #some kind of weird pipe-looking thing

    ('‒', ""),
    ('̷', ""),
    ('̶', ""),
    ('❋', ""),
    ('⸪', ""),
    (' ̷', ""),
    ('―', ""),
    ('﹨', ""), #not a regular backslash
    ('–', ""),
    ('※', ""),
    ('‹', ""),
    ('›', ""),
    ('×', ""),
    ('🞤', ""),
    ('ʾ', ""),
    ('ʿ', ""),
    ('˂', ""),
    ('̾', ''),
    ('˃', ""),
    ("͡" , ""),
    ("·" , ""),
    ("̏" , ""),
    ("+" , ""),
    ("⁜" , ""),
    ("͠" , ""),
    ("!" , ""),
    ("҅" , ""),
    ("҆" , ""),
    ("҄" , ""),
    ("͑" , ""),
    ("͗" , ""),
    ("̆" , ""),
    ("̈" , ""),
    ("̑" , ""),
    ("̒" , ""),
    ("̓" , ""),
    ("̔" , ""),
    ("̕" , ""),
    ("͆" , ""),
    ("͛" , ""),
    ("͞" , ""),
    ("ͨ" , ""),
    #["҃", ""], #this is regular titlo which I am going to try keeping
    ("҇" , ""),
    ("ꙿ" , ""),
    ("꙯" , "҃"), #this seems to be used only ever as a titlo in Supr. so I'm converting to regular titlo. If it ever turns up in new texts as a non-abbreviating diacritic then this will be bad
    ("˜", "҃"), #this seems to be used as a titlo in manuscripts.ru's ostromirs gospel
    ("'" , ""),
    ("(" , ""),
    (")" , ""),
    ("-" , ""),
    ("‐", ""), #weird different kind of hyphen
    ("." , ""),
    (":" , ""),
    ("=" , ""),
    ("?" , ""),
    ("[" , ""),
    ("]" , ""),
    ("{" , ""),
    ("}" , ""),
    ("⊂", ""),
    ('⸭', ""),
    ('⪽', ""),
    ('✢', ""),
    ('́', ""),
    ('̊', ""),
    ('̎', ""), #seems to be some kind of combining diaresis not a quote
    ('˅', ""),
    ("∋", ""), #used once in msru ostromirs gospel, doesn't seem to be any e-letter
    ("∈", ""), #used in Troickij Sbornik similar to the mirrored version above
    ("̂" , ""),
    ("ı", "ꙇ"), #some weird <i> in I think msru psal_dmitrija
    ("Ꙋ" , "оу"),
    ("ОУ" , "оу"),
    ("о҄у" , "оу"),
    ("Ꙑ" , "ъі"),
    ("Ы", "ы"), #this is just downcasing the digraph; it's dealt with separately in the clean-functions
    ("ꙑ" , "ъі"),
    ("Оу" , "оу"),
    ("ѹ" , "оу"),
    ("о̑у" , "оу"),
    ("ꙋ" , "оу"),
    ('ȣ' , "оу"),
    ("A" , "а"),
    ("O" , "о"),
    ("E" , "е"),
    ("C" , "с"),
    ("a" , "а"),
    ("o" , "о"),
    ("e" , "е"),
    ("c" , "с"),
    #["ы" , "ьі"], #this is likely to be detrimental in texts which use Russian ы (often wrongly) to represent /y/ so I deal with it separately for OCS and ORV
    ("ѵ" , "у"),
    ("Ꙃ" , "ѕ"),
    ("s", "ѕ"), #occurs only in numerals in Treatise of the Letters due to bad encoding
    ("Ћ" , "ꙉ"),
    ("y" , "у"),
    ("ꙃ" , "ѕ"),
    ("ћ" , "ꙉ"),
    ("Ⱕ" , "ѧ"),
    ("Я" , "ꙗ"),
    ("Ꙗ", "ꙗ"),
    ("ⱕ" , "ѧ"),
    ("я" , "ꙗ"),
    ("Ҍ" , "ѣ"),
    ("ҍ" , "ѣ"),
    ("Ї" , "і"),
    ("ї" , "і"),
    ("ı", "і"),
    ('I', "і"),
    ("X" , "х"),
    ("x" , "х"),
    ("ѩ" , "ѧ"),
    ("Ѩ" , "ѧ"),
    ("щ" , "шт"), #this could be counterproductive for early OESl. and is reversed below
    ("Щ" , "шт"),
    ("и" , "і"),
    ("И" , "і"),
    ("ꙇ" , "і"),
    ("Ꙇ" , "і"),
    ("ⰹ" , "і"),
    ("ѡ" , "о"),
    ("Ѡ" , "о"),
    ("ꙙ" , "ѧ"),
    ("Ꙙ" , "ѧ"),
    ("А" , "а"),
    ("Б" , "б"),
    ("Ц" , "ц"),
    ("Г" , "г"),
    ("Д" , "д"),
    ("Е" , "е"),
    ("Ж" , "ж"),
    ("Ѕ" , "ѕ"),
    ("З" , "з"),
    ("І" , "і"),
    ("Ꙉ" , "ꙉ"),
    ("ђ" , "г"),
    ("Ђ" , "г"),
    ("К" , "к"),
    ("Л" , "л"),
    ("ꙥ", "л"), #used for palatal /ĺ/
    ("Ꙥ", "л"), #used for palatal /ĺ/
    ("М" , "м"),
    ("Н" , "н"),
    ("О" , "о"),
    ("П" , "п"),
    ("Р" , "р"),
    ("С" , "с"),
    ("Т" , "т"),
    ("Ѹ" , "оу"),
    ("Ф" , "ф"),
    ("Х" , "х"),
    ("Ч" , "ч"),
    ("Ш" , "ш"),
    ("Ъ" , "ъ"),
    ("Ь" , "ь"),
    ("Ѣ" , "ѣ"),
    ("Ю" , "ю"),
    ("Ѫ" , "ѫ"),
    ("Ѭ" , "ѭ"),
    ("В" , "в"),
    ("Ѵ" , "у"),
    ("Ѳ" , "ѳ"),
    ("Ѧ" , "ѧ"),
    ("ꙁ" , "з"),
    ("Ꙁ" , "з"),
    ("ѭ̑" , "ѭ"),
    ("ѥ" , "е"),
    ("Ѥ" , "е"),
    ("ꙉ" , "г"),
    ("ӱ" , "у"),
    ("ӑ" , "а"),
    ("У" , "у"),
    ("ѿ" , "от"),
    ("ѱ" , "пс"),
    ("Ѱ" , "пс"),
    ("ѻ" , "о"),
    ("ⷠ" , "б"),
    ("ⷡ" , "в"),
    ("ⷢ" , "г"),
    ("ⷣ" , "д"),
    ("ⷦ" , "к"),
    ("ⷧ" , "л"),
    ("ⷩ" , "н"),
    ("ⷪ" , "о"),
    ("ⷫ" , "п"),
    ("ⷬ" , "р"),
    ("ⷭ" , "с"),
    ("ⷮ" , "т"),
    ("ⷯ" , "х"),
    ("ⷰ" , "ц"),
    ("ⷱ" , "ч"),
    ("ⷸ" , "г"),
    ("ȥ" , "з"),
    ("ӡ" , "з"),
    ("Ⱒ" , "х"),
    ("ⱒ" , "х"),
    ("Ӡ" , "з"),
    ("й" , "і"),
    ("ѷ" , "у"),
    ("ⱔ" , "ѧ"),
    ("Ⱉ" , "о"),
    ("Ө" , "ѳ"),
    ("Є" , "е"),
    ("є" , "е"),
    ("ʼ" , ""),
    ("ⸯ" , ""),
    ("’" , ""),
    #"ꙗ" , "ѣ"], #not viable if we include early OESl
    ("ѕ" , "з"),
    ("шю" , "шоу"),
    ("чю" , "чоу"),
    ("жю" , "жоу"),
    ("ждю" , "ждоу"),
    ("штю" , "штоу"),
    ("цю" , "цоу"),
    ("шѭ" , "шѫ"),
    ("чѭ" , "чѫ"),
    ("жѭ" , "жѫ"),
    ("ждѭ" , "ждѫ"),
    ("цѭ" , "цѫ"),
    ("штѭ" , "штѫ"),

    ("шꙗ" , "ша"),
    ("чꙗ" , "ча"),
    ("жꙗ" , "жа"),
    ("ждꙗ" , "жда"),
    ("цꙗ" , "ца"),
    ("штꙗ" , "шта"),

    ("шт" , "щ"), #this would be bad if you ever get *šьt sequences that omit the jer, but in my whole autoreconstructed corpus you never do

    (" " , "") #get rid of token-internal whitespace, not needed for unvetted inference because we split on whitespace
]

def normaliseTitloPlacement(raw_word):
    if len(raw_word) > 1 and raw_word[0] == "҃":
        return raw_word[1] + "҃" + raw_word[2:]
    return raw_word #moves titlo from beginning of word to second-place to fit in with most of my data

def nn_deepClean_OCS_ы(raw_word):

    for dirty, clean in deep_clean_map:
        raw_word = raw_word.replace(dirty, clean)
    return normaliseTitloPlacement(raw_word.replace("ы", "ьі")) #usually represents *ьji in OCS

def nn_deepClean_Russian_ы(raw_word):

    for dirty, clean in deep_clean_map:
        raw_word = raw_word.replace(dirty, clean)
    return normaliseTitloPlacement(raw_word.replace("ы", "ъі")) #usually represents *y in OESl. digital texts (often wrongly);

# %%
def getFileText(filename: str):
    file_str = ""
    with open(filename, "r") as text_file:
        with mmap.mmap(text_file.fileno(), length=0, access=mmap.ACCESS_READ) as mmap_text_file:
            for bin_line in iter(mmap_text_file.readline, b""):
                line = bin_line.decode("utf-8").strip()
                file_str += line + "\n"
    return file_str


# %%
file_text = getFileText("../../../Assemanianus/assem_converted_cyr.txt")

# %%
file_text[0:26]

# %%
def getInferenceInputFromString(untagged_text: str, lang="ocs"):
    #split on spaces
    #just get rid of all the shit by applying the normal deep-clean replacements
    #anything that was its own word after splitting on spaces but gets reduced to zero by the deepclean is ignored for tagging purposes, but the offsets need to be remembered so the tags can be aligned with the uncleaned raw text

    cleanFunction = nn_deepClean_OCS_ы if lang == "ocs" else nn_deepClean_Russian_ы

    space_split_words = untagged_text.split()
    inference_empty_tokens_mask = torch.zeros(len(space_split_words), dtype=torch.bool)
    cleaned_split_words = []
    for idx, word in enumerate(space_split_words):
        cleaned_word = removeOOVChars(cleanFunction(word))
        if cleaned_word != "":
            inference_empty_tokens_mask[idx] = True
            cleaned_split_words.append(cleaned_word)
        #else:
            
    return cleaned_split_words, space_split_words, inference_empty_tokens_mask
    # print(" ".join(cleaned_split_words))
    # print(" ".join(space_split_words))
    # print(inference_empty_tokens_mask)


    

# %%
def getInferenceInputFromFilename(filename: str, lang="ocs"):
    return getInferenceInputFromString(getFileText(filename), lang)


# %%
cleaned_split_words, space_split_words, inference_empty_tokens_mask = getInferenceInputFromFilename("../../../Assemanianus/assem_converted_cyr.txt")

# %%
cleaned_split_words[-10:]

# %%
inference_input = getNetworkInferenceInput(cleaned_split_words, torch.tensor([0], dtype=torch.int64))

# %%
len(inference_input)

# %%
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(device)

# %%
class MorphologyLSTMTransformerModel(torch.nn.Module):
    def __init__(self, token_vocab_size=token_vocabulary_size, token_embedding_dim=256, token_seq_length=transformer_window_length, attention_heads=4, trans_layers=4, char_vocab_size=char_vocab_size, char_embedding_dim=32, lstm_hidden_size=64, lstm_layers=1, tag_slots_num=11, tag_slot_embedding_dim=32, decoder_lstm_hidden_size=256):
        super().__init__()

        self.gru_input_dim = decoder_lstm_hidden_size+tag_slot_embedding_dim+16
        
        self.token_embedder = torch.nn.Embedding(num_embeddings=token_vocab_size, embedding_dim=token_embedding_dim, padding_idx=0)
        self.positional_embedder = torch.nn.Embedding(num_embeddings=token_seq_length, embedding_dim=token_embedding_dim)
        transformer_encoder_layer = torch.nn.TransformerEncoderLayer(d_model=token_embedding_dim, nhead=attention_heads, dim_feedforward=4*token_embedding_dim, batch_first=True)
        self.transformer = torch.nn.TransformerEncoder(transformer_encoder_layer, trans_layers)

        self.char_embedder = torch.nn.Embedding(num_embeddings=char_vocab_size, embedding_dim=char_embedding_dim, padding_idx=0)
        self.char_dropout = torch.nn.Dropout(0.1)
        self.lstm = torch.nn.LSTM(input_size=char_embedding_dim, hidden_size=lstm_hidden_size, num_layers=lstm_layers, batch_first=True, bidirectional=True)

        self.word_lstm_tag_downprojection = torch.nn.Linear(tag_slot_embedding_dim*tag_slots_num, 128)
        self.word_level_decoder_lstm = torch.nn.LSTM(input_size=512, hidden_size=decoder_lstm_hidden_size, num_layers=lstm_layers, batch_first=True, bidirectional=False)
        self.word_lstm_STARTTAG_embedding = torch.nn.Parameter(torch.randn(tag_slot_embedding_dim*11))

        self.decoder_gru = torch.nn.GRU(input_size=self.gru_input_dim, hidden_size=128, batch_first=True)

        self.gru_tag_slot_embedders = torch.nn.ModuleList([
            torch.nn.Embedding(num_embeddings=len(pos_dict), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[0]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[1]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[2]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[3]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[4]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[5]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[6]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[7]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[8]), embedding_dim=tag_slot_embedding_dim),
            torch.nn.Embedding(num_embeddings=len(morph_slots_dicts[9]), embedding_dim=tag_slot_embedding_dim)
        ])
        self.gru_slot_positional_embedder = torch.nn.Embedding(num_embeddings=tag_slots_num, embedding_dim=16)
        self.gru_START_embedding = torch.nn.Parameter(torch.randn(tag_slot_embedding_dim))
        self.gru_classifier_heads = torch.nn.ModuleList([
            torch.nn.Linear(128, len(pos_dict)),
            torch.nn.Linear(128, len(morph_slots_dicts[0])),
            torch.nn.Linear(128, len(morph_slots_dicts[1])),
            torch.nn.Linear(128, len(morph_slots_dicts[2])),
            torch.nn.Linear(128, len(morph_slots_dicts[3])),
            torch.nn.Linear(128, len(morph_slots_dicts[4])),
            torch.nn.Linear(128, len(morph_slots_dicts[5])),
            torch.nn.Linear(128, len(morph_slots_dicts[6])),
            torch.nn.Linear(128, len(morph_slots_dicts[7])),
            torch.nn.Linear(128, len(morph_slots_dicts[8])),
            torch.nn.Linear(128, len(morph_slots_dicts[9]))
        ])
        
        self.token_embedding_dim = token_embedding_dim
        self.lstm_hidden_size = lstm_hidden_size
        self.decoder_lstm_hidden_size = decoder_lstm_hidden_size
        self.register_buffer("position_ids", torch.arange(token_seq_length).unsqueeze_(0))
        self.register_buffer("gru_slot_ids", torch.arange(11).unsqueeze_(0))
        self.register_buffer("word_offsets", torch.zeros(242536)) #DELETE

    def gru_decode_training(self, flattened_final_word_vectors, flat_pos_window_tensors, flat_morph_tag_window_tensors):

        N = flattened_final_word_vectors.shape[0] #(N, 256)
        flat_word_vectors_gru_expanded = flattened_final_word_vectors.unsqueeze(1).expand(-1, 11, -1) #(N, 11, 256)
        slot_embeddings = self.gru_slot_positional_embedder(self.gru_slot_ids.expand(N, -1)) #(N, 11, 16)
        gru_START_embedding = self.gru_START_embedding.unsqueeze(0).expand(N, -1) #(N, 32)
        
        prev_tag_embeddings = [gru_START_embedding.unsqueeze(1), self.gru_tag_slot_embedders[0](flat_pos_window_tensors).unsqueeze(1)]
        for i in range(1, 10):
            prev_tag_embeddings.append(self.gru_tag_slot_embedders[i](flat_morph_tag_window_tensors[:, i-1]).unsqueeze(1))
            #print(self.gru_tag_slot_embedders[i], flat_pos_morph_tag_tensors[:, i])
        #produces array of 11 tensors with shape (N, 1, 32)
        
        prev_tag_embeddings = torch.cat(prev_tag_embeddings, dim=1) #(N, 1*11, 32) -> (N, 11, 32)
        #print(flat_word_vectors_gru_expanded.shape, prev_tag_embeddings.shape, slot_embeddings.shape)

        # (N, 11, 256) + (N, 11, 32) + (N, 11, 16) -> (N, 11, 304)
        gru_input = torch.cat([flat_word_vectors_gru_expanded, prev_tag_embeddings, slot_embeddings], dim=2) #the second dimension of the GRU's input is sequence-length, which for training is 11 because we are feeding it the full 11-slot sequence at once, but at inference we feed it each previous time-step's slot-prediction one by one, so the second dimension is 1, hence the difference between flat_word_vectors_gru_expanded (repeat the word-encodings for each of the 11 slots) at training and flat_word_vectors_gru_unsqueezed (just a single representation of the word-encoding fed at each of the 11 timesteps) at inference

        #(N, 11, 128)
        gru_output = self.decoder_gru(gru_input)[0] #the second parameter is the GRU's initial hidden-state which defaults to zeros, which we provide explicitly in the inference-code below because it needs to be replaced for subsequent time-steps with the actual hidden-state outputs of the GRU 

        output_logits = []
        for j in range(11):
            output_logits.append(self.gru_classifier_heads[j](gru_output[:, j, :])) #(N, 128) -> (N, slot_possibilities)
        return output_logits #[(N, slot_possibilities)*11]

    def gru_decode_inference(self, decoder_lstm_hidden_state):

        B = decoder_lstm_hidden_state.shape[0] 
        decoder_lstm_hidden_state_unsqueezed = decoder_lstm_hidden_state.unsqueeze(1) #(B, 1, 256)
        slot_embeddings = self.gru_slot_positional_embedder(self.gru_slot_ids.expand(B, -1)) # (1, 11) -> (B, 11) -> (B, 11, 16)
        gru_START_embedding = self.gru_START_embedding.unsqueeze(0).expand(B, -1) #(B, 32)

        output_logits = []
        predicted_idcs = []
        
        gru_hidden = decoder_lstm_hidden_state.new_zeros(1, B, 128)
        prev_tag_embedding = gru_START_embedding.unsqueeze(1) #(B, 1, 32)
        for j in range(11):
            current_slot_embedding = slot_embeddings[:, j, :].unsqueeze(1) #(B, 1, 16)
            gru_input = torch.cat([decoder_lstm_hidden_state_unsqueezed, prev_tag_embedding, current_slot_embedding], dim=2)
            gru_output, gru_hidden = self.decoder_gru(gru_input, gru_hidden) #here we explicitly provide the hidden-state (initialising it as .new_zeros() above) because at inference we run the GRU step by step and so need to provide it with the previous output's hidden state
            #(B, 1, 128), (1, B, 128) #for this 1-member sequence gru_ouput and gru_hidden are the same except for shape
            
            tag_logit = self.gru_classifier_heads[j](gru_output[:, 0, :]) #(B, 1, 128) -> (B, 128) -> (B, num_slot_options)
            output_logits.append(tag_logit)
            predicted_idx = torch.argmax(tag_logit, dim=1) #(B)
            predicted_idcs.append(predicted_idx)

            prev_tag_embedding = self.gru_tag_slot_embedders[j](predicted_idx).unsqueeze(1) #(B, 1, 32)

        return output_logits, torch.stack(predicted_idcs, dim=1) #[(B, num_slot_options)*11], (B, 11)
        
    def poolWordTokensKeepFlat(self, token_windows, token_windows_loss_masks, token_windows_word_lengths):

        B, W, H = token_windows.shape
        
        flattened_selected_word_tokens = token_windows[token_windows_loss_masks]
        flattened_unpadded_lengths = token_windows_word_lengths[token_windows_word_lengths > 0]
    
        flattened_pooled_tokens = torch.segment_reduce(flattened_selected_word_tokens, 'mean', lengths=flattened_unpadded_lengths)

        return flattened_pooled_tokens

    def batchify_flatshit(self, B, lstm_windows_num_words, combined_final_word_vectors):#, flat_pos_window_tensors, flat_morph_tag_window_tensors):

        #re-batching the flat tag tensors should really be unnecessary and I should keep them batched in my dataloader etc.
        #max_window_word_count = lstm_windows_num_words.max()
        batched_combined_final_word_vectors = combined_final_word_vectors.new_zeros(B, transformer_window_length, combined_final_word_vectors.shape[-1]) #(B, 96, 384)
        
        batch_word_offset = 0
        #print(batched_combined_final_word_vectors.shape)
        for batch_no, num_words in enumerate(lstm_windows_num_words):     
            batched_combined_final_word_vectors[batch_no, :num_words] = combined_final_word_vectors[batch_word_offset:batch_word_offset+num_words]
            batch_word_offset += num_words

        return batched_combined_final_word_vectors #(B, 96, 384)
    
    def batchify_flatshit_inference(self, B, lstm_windows_num_words, combined_final_word_vectors):

        #re-batching the flat tag tensors should really be unnecessary and I should keep them batched in my dataloader etc.
        #max_window_word_count = lstm_windows_num_words.max()
        batched_combined_final_word_vectors = combined_final_word_vectors.new_zeros(B, transformer_window_length, combined_final_word_vectors.shape[-1]) #(B, 96, 384)
                
        batch_word_offset = 0
        #print(batched_combined_final_word_vectors.shape)
        for batch_no, num_words in enumerate(lstm_windows_num_words):     
            batched_combined_final_word_vectors[batch_no, :num_words] = combined_final_word_vectors[batch_word_offset:batch_word_offset+num_words]
            batch_word_offset += num_words

        return batched_combined_final_word_vectors #(B, 96, 384)
    
    def forward(self, token_windows, token_windows_loss_masks, token_windows_word_lengths, lstm_windows, lstm_word_masks, lstm_word_lengths, lstm_windows_num_words, batched_pos_window_tensors=None, batched_morph_tag_window_tensors=None) -> torch.Tensor:
        ### TRANSFORMER ###
        token_embeddings = self.token_embedder(token_windows)
        positional_embeddings = self.positional_embedder(self.position_ids.expand(token_embeddings.size(0), -1))
        padding_mask = (token_windows == 0)
        
        token_states = self.transformer(token_embeddings + positional_embeddings, src_key_padding_mask=padding_mask)
        word_pooled_token_states = self.poolWordTokensKeepFlat(token_states, token_windows_loss_masks, token_windows_word_lengths)

        ### LSTM ###
        B, W, L = lstm_windows.shape #(B, 96, 32)
        flat_lstm_windows = lstm_windows.reshape(B*W, L)
        flat_lstm_word_masks = lstm_word_masks.reshape(B*W)
        flat_unwordpadded_lstm_windows = flat_lstm_windows[flat_lstm_word_masks] #(N, 32)
        
        lstm_char_embeddings = self.char_dropout(self.char_embedder(flat_unwordpadded_lstm_windows)) #(N, 32, 32)
        packed_char_embeddings = torch.nn.utils.rnn.pack_padded_sequence(lstm_char_embeddings, lstm_word_lengths[lstm_word_masks].cpu(), batch_first=True, enforce_sorted=False)

        packed_output, (h_n, c_n) = self.lstm(packed_char_embeddings)
        flat_unpadded_word_vectors = torch.cat([h_n[0], h_n[1]], dim=1) #(N, 128)
        
        combined_final_word_vectors = torch.cat([word_pooled_token_states, flat_unpadded_word_vectors], dim=-1) #(N, 384)

        ### LSTM TAG DECODER ###
        

        if self.training:
            #batched_combined_final_word_vectors, batched_pos_window_tensors, batched_morph_tag_window_tensors = self.batchify_flatshit(B, lstm_windows_num_words, combined_final_word_vectors, flat_pos_window_tensors, flat_morph_tag_window_tensors) #(B, Wmax, 384), (B, Wmax), (B, WMax, 10)
            batched_combined_final_word_vectors = self.batchify_flatshit(B, lstm_windows_num_words, combined_final_word_vectors) #(B, 96, 384)
            
            max_window_word_count = batched_combined_final_word_vectors.shape[1] #this is always gonna be 96 now I've stopped bothering to minimise the window-length of the word-level tensors
            
            word_lstm_STARTTAG_embedding = self.word_lstm_STARTTAG_embedding.unsqueeze(0).unsqueeze(0).expand(B, 1, -1) #(B, 1, 352)
            
            tag_embeddings = [self.gru_tag_slot_embedders[0](batched_pos_window_tensors)] #(B, Wmax) -> (B, 96, 32)
            for i in range(0, 10):
                tag_embeddings.append(self.gru_tag_slot_embedders[i+1](batched_morph_tag_window_tensors[:, :, i])) #each slot selected by i has dimensions (B, 96), same as the POS tensor, so embedding it also gives (B, 96, 32) and they are added to the list for torch.cat
            tag_embeddings = torch.cat(tag_embeddings, dim=2) #(B, 96, 352)
    
            prev_word_tag_embeddings = torch.cat([word_lstm_STARTTAG_embedding, tag_embeddings[:, :-1, :]], dim=1) #(B, 96, 352), with the final tag-embedding pushed off the end by appending the STARTTAG embedding to the start
    
            prev_word_tag_downprojections = self.word_lstm_tag_downprojection(prev_word_tag_embeddings) #(B, 96, 128) #could skip
    
            prev_tag_plus_combined_word_vectors = torch.cat([batched_combined_final_word_vectors, prev_word_tag_downprojections], dim=2) #(B, Wmax, 384) + (B, Wmax, 128) => (B, 96, 512)
            packed_tag_plus_word_vectors = torch.nn.utils.rnn.pack_padded_sequence(prev_tag_plus_combined_word_vectors, lstm_windows_num_words.cpu(), batch_first=True, enforce_sorted=False)
    
            packed_decoder_lstm_output, (h_n, c_n) = self.word_level_decoder_lstm(packed_tag_plus_word_vectors)
            unpacked_decoder_lstm_output, lngths = torch.nn.utils.rnn.pad_packed_sequence(packed_decoder_lstm_output, batch_first=True, total_length=max_window_word_count) #(B, 96, 256)
    
            unpacked_decoder_lstm_output_loss_mask = (unpacked_decoder_lstm_output != 0.0).any(dim=2) #(B, 96)
    
            flattened_final_word_vectors = unpacked_decoder_lstm_output[unpacked_decoder_lstm_output_loss_mask] #(N, 256)

            flat_pos_window_tensors = batched_pos_window_tensors[lstm_word_masks]
            flat_morph_tag_window_tensors = batched_morph_tag_window_tensors[lstm_word_masks]

            output_logits = self.gru_decode_training(flattened_final_word_vectors, flat_pos_window_tensors, flat_morph_tag_window_tensors)

            return output_logits #[(N, slot_possibilities)*11]

        else:
            batched_combined_final_word_vectors = self.batchify_flatshit_inference(B, lstm_windows_num_words, combined_final_word_vectors) #(B, 96, 384)
            max_window_word_count = batched_combined_final_word_vectors.shape[1] #this is always gonna be 96 now I've stopped bothering to minimise the window-length of the word-level tensors
            
            word_lstm_STARTTAG_embedding = self.word_lstm_STARTTAG_embedding.unsqueeze(0).unsqueeze(0).expand(B, 1, -1) #(B, 1, 352)
            
            full_prev_word_tag_embedding = word_lstm_STARTTAG_embedding.clone() #(B, 1, 352)
            full_batch_lstm_hidden = batched_combined_final_word_vectors.new_zeros(1, B, self.decoder_lstm_hidden_size)
            full_batch_lstm_cell = batched_combined_final_word_vectors.new_zeros(1, B, self.decoder_lstm_hidden_size) #(1, B, 256)

            batched_output_logits = [batched_combined_final_word_vectors.new_zeros(B, max_window_word_count, len(pos_dict))]
            for i in range(0, 10):
                batched_output_logits.append(batched_combined_final_word_vectors.new_zeros(B, max_window_word_count, len(morph_slots_dicts[i]))) #[(B, 96, slot_possibilities)*11]
            batched_predicted_idcs = batched_combined_final_word_vectors.new_zeros(B, max_window_word_count, 11, dtype=torch.int64) #(B, 96, 11)

            active_windows_masks_for_each_word_pos = batched_combined_final_word_vectors.new_zeros(max_window_word_count, B, dtype=torch.bool)
            
            for word_pos in range(max_window_word_count):
                active_windows_mask = word_pos < lstm_windows_num_words #(B) with True for windows that still have words at word_pos
                active_windows_masks_for_each_word_pos[word_pos] = active_windows_mask

                active_batched_combined_final_word_vectors = batched_combined_final_word_vectors[active_windows_mask]
                lstm_hidden = full_batch_lstm_hidden[:, active_windows_mask, :] #(1, Bactive, 256)
                lstm_cell = full_batch_lstm_cell[:, active_windows_mask, :] #(1, Bactive, 256)
                prev_word_tag_embedding = full_prev_word_tag_embedding[active_windows_mask] #(Bactive, 1, 352)
                
                prev_word_tag_downprojection = self.word_lstm_tag_downprojection(prev_word_tag_embedding) #(Bact, 1, 128) #could skip
                prev_tag_plus_combined_word_vec = torch.cat([active_batched_combined_final_word_vectors[:, word_pos:word_pos+1, :], prev_word_tag_downprojection], dim=2) #(Bact, 1, 384) + (Bact, 1, 128) -> (Bact, 1, 512)

                _, (lstm_hidden, lstm_cell) = self.word_level_decoder_lstm(prev_tag_plus_combined_word_vec, (lstm_hidden, lstm_cell)) #h_n and c_n are (1, Bact, 256)

                output_logits, predicted_idcs = self.gru_decode_inference(lstm_hidden[0]) #[(Bact, num_slot_options)*11], (Bact, 11)

                tag_embeddings = []
                batched_predicted_idcs[active_windows_mask, word_pos] = predicted_idcs
                for i in range(0, 11):
                    tag_embeddings.append(self.gru_tag_slot_embedders[i](predicted_idcs[:, i])) #(Bact) -> (Bact, 32)       
                    batched_output_logits[i][active_windows_mask, word_pos] = output_logits[i] #[(B, 96, slot_possibilities)*11]
                                          
                prev_word_tag_embedding = torch.cat(tag_embeddings, dim=1).unsqueeze(1) #(Bact, 1, 352)
                full_prev_word_tag_embedding.zero_()
                full_prev_word_tag_embedding[active_windows_mask, :, :] = prev_word_tag_embedding #(B, 1, 352), with only Bact non-zero rows

                full_batch_lstm_hidden.zero_()
                full_batch_lstm_cell.zero_()

                full_batch_lstm_hidden[:, active_windows_mask] = lstm_hidden #I need to scatter these hidden and cell states back out across the full B number of batches so that selection by the activity mask (which is of length B) still works
                full_batch_lstm_cell[:, active_windows_mask] = lstm_cell

            return batched_output_logits, batched_predicted_idcs, active_windows_masks_for_each_word_pos #[(B, 96, slot_possibilities)*11], (B, 96, 11), (96, B)

# %%
class inferenceWindowsDataset(torch.utils.data.Dataset):
    def __init__(self, token_windows, token_window_loss_masks, token_window_word_lengths, lstm_windows, lstm_word_masks, lstm_word_lengths, lstm_windows_num_words, global_word_ids, context_scores):
        self.token_windows = token_windows
        self.token_window_loss_masks = token_window_loss_masks
        self.token_window_word_lengths = token_window_word_lengths
        self.lstm_windows = lstm_windows
        self.lstm_word_masks = lstm_word_masks
        self.lstm_word_lengths = lstm_word_lengths
        self.lstm_windows_num_words = lstm_windows_num_words
        self.global_word_ids = global_word_ids
        self.context_scores = context_scores

    def __len__(self):
        return len(self.token_windows)

    def __getitem__(self, idx):
        
        return {'token_windows': self.token_windows[idx], 'token_window_loss_masks': self.token_window_loss_masks[idx], 'token_window_word_lengths': self.token_window_word_lengths[idx], 'lstm_windows': self.lstm_windows[idx], 'lstm_word_masks': self.lstm_word_masks[idx], 'lstm_word_lengths': self.lstm_word_lengths[idx], 'lstm_windows_num_words': self.lstm_windows_num_words[idx], 'global_word_ids': self.global_word_ids[idx], 'context_scores': self.context_scores[idx]}

# %%
methodii_episcopii_file = "../../random_old_bulgarian_texts_from_sofia_corpus_to_use_as_pre_training/Methodii episcopi revelatione de regibus et novissimis diebus.txt"
assem_file = "../../../Assemanianus/assem_converted_cyr.txt"
savv_file = "../../../Savvina_Kniga/savv_verse_per_line.txt"
cleaned_split_words, space_split_words, inference_empty_tokens_mask = getInferenceInputFromFilename(savv_file, lang="orv")
inference_input = getNetworkInferenceInput(cleaned_split_words, torch.tensor([0], dtype=torch.long))

# %%
savv_cleaned_words = []
#izb1073_cleaned_words = []
savv_path = "../../../Savvina_Kniga/savv_full_words.csv"
msru_isb1073_path = "../../manuscript.ru_stealing/msru_izbornik1073_words.csv"
for row in csv.DictReader(open(savv_path, "r"), delimiter="|"):
    savv_cleaned_words.append(row["deep_cleaned"])

# %%
izb1073_inference_input = getNetworkInferenceInput(izb1073_cleaned_words, torch.tensor([0], dtype=torch.long))
savv_inference_input = getNetworkInferenceInput(savv_cleaned_words, torch.tensor([0], dtype=torch.long))

# %%
savv_cleaned_words[-30:]

# %%
print(savv_inference_input[0].shape)
#inference_input[0][-1], global_word_ids[-2], context_scores[-2], global_word_ids[-1], context_scores[-1]

# %%

inference_dataset = inferenceWindowsDataset(*inference_input)
inference_data_loader = torch.utils.data.DataLoader(inference_dataset, batch_size=32, shuffle=False)
inference_data_loader_iter = iter(inference_data_loader)

# %%
network = MorphologyLSTMTransformerModel().to(device)
network.load_state_dict(torch.load("bert_pretrained_lstm_decoder_tokeniser_8000_best_checkpoint_epoch19.pt", map_location=device))

# %%
def performInferenceOnAllBatches(inference_input):
    inference_dataset = inferenceWindowsDataset(*inference_input)
    inference_data_loader = torch.utils.data.DataLoader(inference_dataset, batch_size=32, shuffle=False)
    inference_data_loader_iter = iter(inference_data_loader)

    network.eval()
    all_predicted_idcs = []
    all_global_word_ids = []
    all_context_scores = []
    all_lstm_masks = []
    with torch.inference_mode():
        for batch in inference_data_loader_iter:
            tkn_wndw = batch['token_windows'].to(device)
            tkn_msks = batch['token_window_loss_masks'].to(device)
            tkn_lngths = batch['token_window_word_lengths'].to(device)
            lstm_wndws = batch['lstm_windows'].to(device)
            lstm_msks = batch['lstm_word_masks'].to(device)
            lstm_lngths = batch['lstm_word_lengths'].to(device) #this is a flattened list of the lengths of all the full words in the batch
            lstm_wndws_num_wrds = batch['lstm_windows_num_words'].to(device) #this is a flattened list of the number of words in each window in the batch

            global_word_ids = batch['global_word_ids']
            context_scores = batch['context_scores']

            all_global_word_ids.append(global_word_ids)
            all_context_scores.append(context_scores)
            all_lstm_masks.append(lstm_msks)
   
            _, batched_predicted_idcs, _ = network(tkn_wndw, tkn_msks, tkn_lngths, lstm_wndws, lstm_msks, lstm_lngths, lstm_wndws_num_wrds)
            all_predicted_idcs.append(batched_predicted_idcs)

    return torch.cat(all_predicted_idcs, dim=0), torch.cat(all_global_word_ids, dim=0), torch.cat(all_context_scores, dim=0), torch.cat(all_lstm_masks, dim=0)


# %%
network.eval()
try:
    batch = next(inference_data_loader_iter)
except StopIteration:
    print("Reached end of dataset")    
tkn_wndw = batch['token_windows'].to(device)
tkn_msks = batch['token_window_loss_masks'].to(device)
tkn_lngths = batch['token_window_word_lengths'].to(device)
lstm_wndws = batch['lstm_windows'].to(device)
lstm_msks = batch['lstm_word_masks'].to(device)
lstm_lngths = batch['lstm_word_lengths'].to(device) #this is a flattened list of the lengths of all the full words in the batch
lstm_wndws_num_wrds = batch['lstm_windows_num_words'].to(device) #this is a flattened list of the number of words in each window in the batch

global_word_ids = batch['global_word_ids']
context_scores = batch['context_scores']

#print(lstm_wndws_num_wrds)

with torch.inference_mode():    
    batched_output_logits, batched_predicted_idcs, active_windows_masks_for_each_word_pos = network(tkn_wndw, tkn_msks, tkn_lngths, lstm_wndws, lstm_msks, lstm_lngths, lstm_wndws_num_wrds)


# %%
def getContextMaxedTags(batched_predicted_idcs: torch.Tensor, global_word_ids: torch.Tensor, context_scores: torch.Tensor, lstm_masks: torch.Tensor):

    ##NB the flattened tensors need to be obtained from ALL the batches of the inference data and concatenated before the context-maxed predictions are chosen, because some words will appear across batch boundaries


    word_start_bools = torch.zeros_like(global_word_ids, dtype=torch.bool)
    
    word_start_bools[:, 1:] = (global_word_ids[:, 1:] != global_word_ids[:, :-1]) & (global_word_ids[:, 1:] != -1)
    word_start_bools[:, 0] = global_word_ids[:, 0] != -1

    flattened_global_word_ids = global_word_ids[word_start_bools]
    flattened_context_scores = context_scores[word_start_bools]
    flattened_predicted_idcs = batched_predicted_idcs[lstm_masks]

    ###HERE YOU NEED TO CONCATENATE THE flattened_ TENSORS FROM ALL BATCHES BEFORE SORTING ETC.
    #######

    sorted_context_score_idxs = flattened_context_scores.argsort(descending=True)
    context_sorted_global_word_ids = flattened_global_word_ids[sorted_context_score_idxs]
    context_sorted_predicted_idcs = flattened_predicted_idcs[sorted_context_score_idxs]

    context_sorted_word_id_sorted_idcs = context_sorted_global_word_ids.argsort(stable=True, descending=False)

    context_sorted_global_word_ids = context_sorted_global_word_ids[context_sorted_word_id_sorted_idcs]
    context_sorted_predicted_idcs = context_sorted_predicted_idcs[context_sorted_word_id_sorted_idcs]

    keep_idcs = torch.ones_like(flattened_global_word_ids, dtype=torch.bool)
    keep_idcs[1:] = context_sorted_global_word_ids[1:] != context_sorted_global_word_ids[:-1]

    final_word_ids = context_sorted_global_word_ids[keep_idcs]
    final_prediction_idcs = context_sorted_predicted_idcs[keep_idcs]


    return final_prediction_idcs, final_word_ids


# idx = 5
# stringifyPosTensor(batched_predicted_idcs[idx, :, 0]), global_word_ids[idx], context_scores[idx], stringifyTokensTensor(tkn_wndw[idx], True), tkn_msks[idx]

# %%
all_predicted_idcs, all_global_word_ids, all_context_scores, all_lstm_masks = performInferenceOnAllBatches(savv_inference_input)

# %%
final_prediction_idcs, final_word_ids = getContextMaxedTags(all_predicted_idcs, all_global_word_ids, all_context_scores, all_lstm_masks)

print(stringifyPosTensor(final_prediction_idcs[1000:1050, 0]))
print(" ".join(izb1073_cleaned_words[1000:1050]))
print(stringifyMorphTagsTensor(final_prediction_idcs[1000:1050, 1:]))
print(inference_empty_tokens_mask.shape, len(cleaned_split_words), len(space_split_words))

csv_lines = ""
with open("inference_output.csv", "w") as output_file:
    for i in range(len(izb1073_cleaned_words)):
        line = izb1073_cleaned_words[i]
        pos = stringifySinglePos(final_prediction_idcs[i][0].item())
        morph_tag = stringifySingleMorphTag(final_prediction_idcs[i][1:])

        line += "|" + pos + "|" + morph_tag + "\n"

        csv_lines += line

    output_file.write(csv_lines)

# %%
idx = 0
active_word_mask = active_windows_masks_for_each_word_pos.T[idx]
window_pos_tensor = batched_predicted_idcs[idx, :, 0][active_word_mask]
window_morph_tags_tensor = batched_predicted_idcs[idx, :, 1:][active_word_mask]
active_lstm_window = lstm_wndws[idx][active_word_mask]
print(stringifyPosTensor(window_pos_tensor))
print(stringifyLSTMWindow(active_lstm_window))
print(stringifyMorphTagsTensor(window_morph_tags_tensor))

# %%
#stringifyPosTensor(flat_pos_window_tensors[1300:1400]), stringifyPosTensor(idcs[0][1300:1400])



for i in range(600,700):
    #actual_pos = stringifyPosTensor(flat_pos_window_tensors[i:i+1])
    predicted_pos = stringifyPosTensor(batched_predicted_idcs[i:i+1, 0])
    #actual_morph_tag = stringifyMorphTagsTensor(flat_morph_tag_tensors[i:i+1])
    predicted_morph_tag = stringifyMorphTagsTensor(batched_predicted_idcs[i:i+1, 1:])
    word = stringifyLSTMWindowEntry(lstm_wndws[lstm_msks][i])
    
    # if actual_pos != predicted_pos:
    #     predicted_pos = Fore.RED+predicted_pos+Style.RESET_ALL
    # if actual_morph_tag != predicted_morph_tag:
    #     predicted_morph_tag = Fore.RED+predicted_morph_tag+Style.RESET_ALL
    
    print(predicted_pos, predicted_morph_tag, word)


