# Мячик скачет по сцене и отталкивается от краёв.
# (своя задача, тема: всегда и отскок)

costumes "assets/ball.svg";

point_in_direction 45;

onflag {
    forever {
        move 5;
        if_on_edge_bounce;
    }
}
