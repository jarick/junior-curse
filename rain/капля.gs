# Капелька падает из тучки.
# Каждый раз, когда программа создаёт клона, появляется новая капелька.
# (своя задача, тема: клоны)

costumes "assets/ball.svg";

hide;

onflag {
    forever {
        clone;
        wait 0.4;
    }
}

onclone {
    show;
    set_x random(-60, 60);
    set_y 120;
    repeat 20 {
        change_y -15;
        wait 0.05;
    }
    delete_this_clone;
}
