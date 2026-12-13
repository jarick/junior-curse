# Кот слушается стрелок.
# Нажми зелёный флажок, а потом нажимай стрелки на клавиатуре —
# кот поедет в ту сторону.
# (своя задача, тема: клавиши)

costumes "assets/cat.svg";

onflag {
    say "Води меня стрелками";
}

onkey "right arrow" {
    change_x 20;
}
onkey "left arrow" {
    change_x -20;
}
onkey "up arrow" {
    change_y 20;
}
onkey "down arrow" {
    change_y -20;
}
