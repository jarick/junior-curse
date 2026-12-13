# Кот мяукает.
# Нажми зелёный флажок, а потом щёлкни по коту — он мяукнет.
# (своя задача, тема: звук)

costumes "assets/cat.svg";
sounds "assets/meow.wav" as "Мяу";

onflag {
    say "Щёлкни по мне — я мяукну";
}

onclick {
    play_sound_until_done "Мяу";
    say "Мяу!";
}
