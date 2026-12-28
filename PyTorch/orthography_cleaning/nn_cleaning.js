#!/usr/bin/node
const nn_OCS_OESl_deepClean_map = new Array(
    ["sic" , ""],
    ["Ꙍ" , "о"],
    ["•" , ""],

    ["0" , ""],
    ["1" , ""],
    ["2" , ""],
    ["3" , ""],
    ["4" , ""],
    ["5" , ""],
    ["6" , ""],
    ["7" , ""],
    ["8" , ""],
    ["9" , ""],

    ["∽", ""],
    ["∼", ""],
    ['⩫', ""],
    ['̛', ""],

    ["∻", ""],
    ["◦", ""],
    [";", ""],
    ["^", ""],
    ['⸱' , ""],
    ["⸱" , ""],
    [',', ""],
    ['⁘', ''],
    ['Ꙅ', 'ꙅ'],
    ['ꙅ', "ѕ"], //apparently this is a reversed /dz/ but fucked if I know
    ['ꙍ' , "о"],
    ['­' , ""],
    ['ⷶ' , "а"],
    ['¬' , ""],
    ['ⷲ' , "ш"],
    ['ⷨ' , "м"],
    ['ꙸ' , "ъ"],
    ['ꙷ' , "у"],
    ['ⷽ' , "ѧ"],
    ['ⷤ' , "ж"],
    ['' , ""],
    ['ⷳ' , "щ"],
    ['ⷴ' , "ѳ"],
    ['ᴤ', "ѕ"],
    ['͠' , "҃"], //long curvey titlo used in yagichev_zlatoust
    ["⁖" , ""],
    ['ⷷ' , "е"],
    ['ꚟ', 'ѥ'],
    ['ꙻ', "ѡ"],
    ['̋' , ""],
    ['ⷺ' , "ѣ"],
    ['꙼' , ""],
    ['́' , ""],
    ['ⷹ' , "ꙋ"],
    ['ⷥ', "з"],
    ["ꚞ", "ф"],
    ['ⷻ', 'ю'],
    ['ⷼ', 'ꙗ'],
    ['ꙺ', 'ь'],
    ['ꙶ', 'ї'],
    ['ꙹ', 'ы'],
    ['ꙛ' , "ѫ"],
    ['ⷾ' , "ѫ"],
    ["ⷿ", "ѭ"],
    ["ꙴ", "є"],
    ["ˢ", "ѕ"],
    ['Ѻ' , "о"],
    ['ꙕ' , "ю"],
    ["k" , "к"], //only occurs in kratuk_zlatostruy kенодохиѥ so I don't know what it should be replaced with
    ['<' , ""],




    ["꙽" , ""],
    ["j" , "і"],
    ["\uF002" , ""],
    ["\uF102" , ""],
    ["$" , ""], //these four are characters which I may or may not use to indicate supralinears in the database
    ["@" , ""],
    ["—" , ""],
    ["·" , ""],
    ["̇" , ""],
    ["\u0308" , ""],
    ["Ѿ" , "от"],
    ["ѿ" , "от"],
    ["оⷮ" , "от"],
    ["⁛" , ""],
    ["῾" , ""],
    ["᾽" , ""],
    ["̅" , ""],
    ["̄" , ""],
    ["̀" , ""],
    [">" , ""],
    ["/" , ""],
    ["\\", ""],
    ["\"" , ""],
    ['̏', ""],
    ['̾', ""],
    ['͛', ""],


    ["∞", ""],
    ["҇", ""],
    ["ⱑ", "ѧ"], //use in Savvina Kniga and some other places for post-consonantal front-nasal
    ["ꙵ", ""],
    ["ꙩ", "о"],
    ["꠸", ""],
    ["~", ""],
    ['⃓', ""], //some kind of weird pipe-looking thing

    ['‒', ""],
    ['̷', ""],
    ['̶', ""],
    ['❋', ""],
    ['⸪', ""],
    [' ̷', ""],
    ['―', ""],
    ['﹨', ""], //not a regular backslash
    ['–', ""],
    ['※', ""],
    ['‹', ""],
    ['›', ""],
    ['×', ""],
    ['🞤', ""],
    ['ʾ', ""],
    ['ʿ', ""],
    ['˂', ""],
    ['̾', ''],
    ['˃', ""],
    ["͡" , ""],
    ["·" , ""],
    ["̏" , ""],
    ["+" , ""],
    ["⁜" , ""],
    ["͠" , ""],
    ["!" , ""],
    ["҅" , ""],
    ["҆" , ""],
    ["҄" , ""],
    ["͑" , ""],
    ["͗" , ""],
    ["̆" , ""],
    ["̈" , ""],
    ["̑" , ""],
    ["̒" , ""],
    ["̓" , ""],
    ["̔" , ""],
    ["̕" , ""],
    ["͆" , ""],
    ["͛" , ""],
    ["͞" , ""],
    ["ͨ" , ""],
    //["҃", ""], //this is regular titlo which I am going to try keeping
    ["҇" , ""],
    ["ꙿ" , ""],
    ["꙯" , "҃"], //this seems to be used only ever as a titlo in Supr. so I'm converting to regular titlo. If it ever turns up in new texts as a non-abbreviating diacritic then this will be bad
    ["˜", "҃"], //this seems to be used as a titlo in manuscripts.ru's ostromirs gospel
    ["'" , ""],
    ["(" , ""],
    [")" , ""],
    ["-" , ""],
    ["‐", ""], //weird different kind of hyphen
    ["." , ""],
    [":" , ""],
    ["=" , ""],
    ["?" , ""],
    ["[" , ""],
    ["]" , ""],
    ["{" , ""],
    ["}" , ""],
    ["⊂", ""],
    ['⸭', ""],
    ['⪽', ""],
    ['✢', ""],
    ['́', ""],
    ['̊', ""],
    ['̎', ""], //seems to be some kind of combining diaresis not a quote
    ['˅', ""],
    ["∋", ""], //used once in msru ostromirs gospel, doesn't seem to be any e-letter
    ["∈", ""], //used in Troickij Sbornik similar to the mirrored version above
    ["̂" , ""],

    ["", ""], //this is some crap from VMC that looks like a я when I paste it into KWrite but otherwise seems to be PUA
    ["҃", ""], //VMC
    ["҃", ""], //VMC
    ["҃", ""], //VMC
    ["︡", ""], //VMC
    ["︡", ""], //VMC
    ["᷆", ""], //VMC
    ["⸌", ""], //VMC

    ["ı", "ꙇ"], //some weird <i> in I think msru psal_dmitrija
    ["Ꙋ" , "оу"],
    ["ОУ" , "оу"],
    ["о҄у" , "оу"],
    ["Ꙑ" , "ъі"],
    ["Ы", "ы"], //this is just downcasing the digraph; it's dealt with separately in the clean-functions
    ["ꙑ" , "ъі"],
    ["Оу" , "оу"],
    ["ѹ" , "оу"],
    ["о̑у" , "оу"],
    ["ꙋ" , "оу"],
    ['ȣ' , "оу"],
    ["A" , "а"],
    ["O" , "о"],
    ["E" , "е"],
    ["C" , "с"],
    ["a" , "а"],
    ["o" , "о"],
    ["e" , "е"],
    ["c" , "с"],
    //["ы" , "ьі"], //this is likely to be detrimental in texts which use Russian ы (often wrongly) to represent /y/ so I deal with it separately for OCS and ORV
    ["ѵ" , "у"],
    ["Ꙃ" , "ѕ"],
    ["s", "ѕ"], //occurs only in numerals in Treatise of the Letters due to bad encoding
    ["Ћ" , "ꙉ"],
    ["y" , "у"],
    ["ꙃ" , "ѕ"],
    ["ћ" , "ꙉ"],
    ["Ⱕ" , "ѧ"],
    ["Я" , "ꙗ"],
    ["Ꙗ", "ꙗ"],
    ["ⱕ" , "ѧ"],
    ["я" , "ꙗ"],
    ["Ҍ" , "ѣ"],
    ["ҍ" , "ѣ"],
    ["Ї" , "і"],
    ["ї" , "і"],
    ["ı", "і"],
    ['I', "і"],
    ["X" , "х"],
    ["x" , "х"],
    ["ѩ" , "ѧ"],
    ["Ѩ" , "ѧ"],
    ["щ" , "шт"], //this could be counterproductive for early OESl. and is reversed below
    ["Щ" , "шт"],
    ["и" , "і"],
    ["И" , "і"],
    ["ꙇ" , "і"],
    ["Ꙇ" , "і"],
    ["ⰹ" , "і"],
    ["ѡ" , "о"],
    ["Ѡ" , "о"],
    ["ꙙ" , "ѧ"],
    ["Ꙙ" , "ѧ"],
    ["А" , "а"],
    ["Б" , "б"],
    ["Ц" , "ц"],
    ["Г" , "г"],
    ["Д" , "д"],
    ["Е" , "е"],
    ["Ж" , "ж"],
    ["Ѕ" , "ѕ"],
    ["З" , "з"],
    ["І" , "і"],
    ["Ꙉ" , "ꙉ"],
    ["ђ" , "г"],
    ["Ђ" , "г"],
    ["К" , "к"],
    ["Л" , "л"],
    ["ꙥ", "л"], //used for palatal /ĺ/
    ["Ꙥ", "л"], //used for palatal /ĺ/
    ["М" , "м"],
    ["Н" , "н"],
    ["О" , "о"],
    ["П" , "п"],
    ["Р" , "р"],
    ["С" , "с"],
    ["Т" , "т"],
    ["Ѹ" , "оу"],
    ["Ф" , "ф"],
    ["Х" , "х"],
    ["Ч" , "ч"],
    ["Ш" , "ш"],
    ["Ъ" , "ъ"],
    ["Ь" , "ь"],
    ["Ѣ" , "ѣ"],
    ["Ю" , "ю"],
    ["Ѫ" , "ѫ"],
    ["Ѭ" , "ѭ"],
    ["В" , "в"],
    ["Ѵ" , "у"],
    ["Ѳ" , "ѳ"],
    ["Ѧ" , "ѧ"],
    ["ꙁ" , "з"],
    ["Ꙁ" , "з"],
    ["ѭ̑" , "ѭ"],
    ["ѥ" , "е"],
    ["Ѥ" , "е"],
    ["ꙉ" , "г"],
    ["ӱ" , "у"],
    ["ӑ" , "а"],
    ["У" , "у"],
    ["ѿ" , "от"],
    ["ѱ" , "пс"],
    ["Ѱ" , "пс"],
    ["ѻ" , "о"],
    ["ⷠ" , "б"],
    ["ⷡ" , "в"],
    ["ⷢ" , "г"],
    ["ⷣ" , "д"],
    ["ⷦ" , "к"],
    ["ⷧ" , "л"],
    ["ⷩ" , "н"],
    ["ⷪ" , "о"],
    ["ⷫ" , "п"],
    ["ⷬ" , "р"],
    ["ⷭ" , "с"],
    ["ⷮ" , "т"],
    ["ⷯ" , "х"],
    ["ⷰ" , "ц"],
    ["ⷱ" , "ч"],
    ["ⷸ" , "г"],
    ["ȥ" , "з"],
    ["ӡ" , "з"],
    ["Ⱒ" , "х"],
    ["ⱒ" , "х"],
    ["Ӡ" , "з"],
    ["й" , "і"],
    ["ѷ" , "у"],
    ["ⱔ" , "ѧ"],
    ["Ⱉ" , "о"],
    ["Ө" , "ѳ"],
    ["Є" , "е"],
    ["є" , "е"],
    ["ʼ" , ""],
    ["ⸯ" , ""],
    ["’" , ""],
    //["ꙗ" , "ѣ"], //not viable if we include early OESl
    ["ѕ" , "з"],
    ["шю" , "шоу"],
    ["чю" , "чоу"],
    ["жю" , "жоу"],
    ["ждю" , "ждоу"],
    ["штю" , "штоу"],
    ["цю" , "цоу"],
    ["шѭ" , "шѫ"],
    ["чѭ" , "чѫ"],
    ["жѭ" , "жѫ"],
    ["ждѭ" , "ждѫ"],
    ["цѭ" , "цѫ"],
    ["штѭ" , "штѫ"],

    ["шꙗ" , "ша"],
    ["чꙗ" , "ча"],
    ["жꙗ" , "жа"],
    ["ждꙗ" , "жда"],
    ["цꙗ" , "ца"],
    ["штꙗ" , "шта"],

    ["шт" , "щ"], //this would be bad if you ever get *šьt sequences that omit the jer, but in my whole autoreconstructed corpus you never do

    [" " , ""], //get rid of token-internal whitespace
);

const allowedBaseCharSet = new Set(
    ["ш",
    "ѭ",
    "ѳ",
    "ъ",
    "ю",
    "ч",
    "х",
    "н",
    "е",
    "о",
    "к",
    "м",
    "ж",
    "і",
    "а",
    "в",
    "з",
    "ф",
    "р",
    "҂",
    "с",
    "ѧ",
    "ь",
    "ц",
    "ѯ",
    "г",
    "ⱖ",
    "ѫ",
    "б",
    "т",
    "ѣ",
    "д",
    "у",
    "л",
    "п",
    "ҁ", //think it's a numeral so kinda need it
    "ꙗ",
    "щ",
    "҃"] //titlo
);

const replaceUnkChars = (deep_cleaned_word) => {

    let unked_word = "";
    for(const char of deep_cleaned_word) {
        if(allowedBaseCharSet.has(char)) {
            unked_word += char;
        }
        else {
            unked_word += "<unk>";
        }
    }
    return unked_word;
};

const nn_deepClean_OCS_ы = (raw_word) => {

    let cleaned_word = raw_word
    for(const pair of nn_OCS_OESl_deepClean_map) {
        cleaned_word = cleaned_word.replaceAll(pair[0], pair[1]);
    }
    return cleaned_word.replaceAll("ы", "ьі"); //usually represents *ьji in OCS

};

const normaliseTitloPlacement = (raw_word) => {
    const titlo_first_regex = /(^҃)./;

    return raw_word.replace(/^҃(.)/, "$1҃"); //moves titlo from beginning of word to second-place to fit in with most of my data
};

const nn_deepClean_Russian_ы = (raw_word) => {

    let cleaned_word = raw_word
    for(const pair of nn_OCS_OESl_deepClean_map) {
        cleaned_word = cleaned_word.replaceAll(pair[0], pair[1]);
    }
    return normaliseTitloPlacement(cleaned_word.replaceAll("ы", "ъі")); //usually represents *y in OESl. digital texts (often wrongly);

};

module.exports = {nn_deepClean_OCS_ы, nn_deepClean_Russian_ы, replaceUnkChars};
