# Колобок катится по сцене.
# Нажми зелёный флажок, а потом стрелки влево и вправо —
# колобок покатится и будет крутиться, как настоящий.
# (своя задача, тема: движение и клавиши)

costumes "assets/kolobok.svg";

set_rotation_style_all_around;
set_x 0;
set_y 0;

onflag {
    say "Нажимай стрелки влево и вправо!";
    forever {
        if key_pressed("right arrow") {
            change_x 15;
            turn_right 15;
        }
        if key_pressed("left arrow") {
            change_x -15;
            turn_left 15;
        }
        if x_position() > 180 {
            set_x 180;
        }
        if x_position() < -180 {
            set_x -180;
        }
    }
}
