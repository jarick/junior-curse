#!/usr/bin/env python3
"""Собирает «рассыпанные» копии проектов Scratch для сборки руками.

Берёт все файлы *.sb3 в этой папке и во вложенных папках и рядом с каждым
создаёт копию <имя>-puzzle.sb3. В копии расцеплено всё: блоки лежат
поодиночке в случайном порядке, связи next/parent убраны, а из гнёзд
вынуты и тела условий, и репортёры, и сами условия — ребёнок собирает
программу с нуля, вставляя блоки в гнёзда.

Что остаётся нетронутым:
  * костюмы, звуки, фон, переменные, списки, комментарии;
  * тени — значения по умолчанию в полях (например, пустая строка
    в «сказать» или текст вопроса в «спросить»): это не блоки для сборки;
  * сообщение внутри «сказать» и «спросить»: «сказать (склейка …)» ребёнок
    тащит одним куском, разбирать его на части незачем — только путается;
  * свои блоки-библиотеки (имя начинается с карта_): они остаются
    собранными, ребёнок берёт их готовыми и просто использует.

Запуск:  python make_puzzles.py
"""

import json
import random
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUFFIX = "-puzzle"

# рабочее поле Scratch, по которому раскладываем блоки
AREA_W = 1200
AREA_H = 560          # по этой высоте растягиваем ряды
MARGIN_X = 40
MARGIN_Y = 40
ROW_GAP = 60          # зазор между рядами
MIN_GAP = 60          # минимальный зазор между блоками в ряду
WIDTH_FACTOR = 1.15   # запас к оценке ширины, чтобы блоки точно не налезали

# эти блоки не рассыпаем: они остаются готовой цепочкой от флажка
KEEP_OPCODES = (
    "data_showvariable",
    "data_hidevariable",
    "data_showlist",
    "data_hidelist",
)

# свои блоки-библиотеки (имена начинаются с этих приставок) не рассыпаем:
# ребёнок получает их готовыми и просто использует
LIBRARY_PREFIXES = ("словарь_", "счётчик_")
LIBRARY_GAP = 700     # разнос готовых блоков по горизонтали

LIBRARY_TO_SCATTER = {
    "dictionary": ("словарь_",),
    "counter": ("счётчик_",),
}

# значения-«переменная» и «список» внутри гнёзд: код примитива -> (блок, поле)
PRIMITIVES = {
    12: ("data_variable", "VARIABLE"),
    13: ("data_listcontents", "LIST"),
}

# у этих блоков сообщение не разбираем: «сказать (склейка …)» и
# «спросить (склейка …)» остаются одним куском
MESSAGE_OPCODES = (
    "looks_say",
    "looks_sayforsecs",
    "sensing_askandwait",
)

# примерные размеры блоков, которые рисуются выше обычной строки
TALL_BLOCKS = {
    "control_if": 118,
    "control_if_else": 160,
    "control_repeat": 118,
    "control_repeat_until": 118,
    "control_forever": 110,
}

CHAR_W = 8      # ширина символа в подписи блока
BLOCK_PAD = 48  # рамка и иконки блока

# ширина подписей у блоков, где текст не в гнезде, а в самом блоке
BASE_WIDTH = {
    "event_whenflagclicked": 200,
    "sensing_askandwait": 170,   # «спросить … и ждать»
    "looks_say": 90,             # «сказать …»
    "looks_sayforsecs": 140,
    "data_setvariableto": 150,   # «задать X значение …»
    "data_changevariableby": 160,
    "data_showvariable": 60,
    "sensing_answer": 90,        # «ответ»
}


def text_len(block: dict, blocks: dict, depth: int = 0) -> int:
    """Примерная длина подписи блока вместе с вложенными в него блоками."""
    if depth > 6:
        return 0
    total = 0
    for value in (block.get("inputs") or {}).values():
        if not isinstance(value, list):
            continue
        for part in value:
            if isinstance(part, list) and part and part[0] == 10:
                total += len(str(part[1]))
            elif isinstance(part, str) and part in blocks:
                total += text_len(blocks[part], blocks, depth + 1)
    for value in (block.get("fields") or {}).values():
        if isinstance(value, list) and value:
            total += len(str(value[0]))
    return total


def block_size(block: dict, blocks: dict) -> tuple[int, int]:
    base = BASE_WIDTH.get(block["opcode"], BLOCK_PAD)
    width = base + text_len(block, blocks) * CHAR_W
    height = TALL_BLOCKS.get(block["opcode"], 48)
    return int(width * WIDTH_FACTOR), height


def message_blocks(blocks: dict) -> set[str]:
    """Блоки, которые лежат внутри сообщений «сказать» и «спросить».

    Сами «сказать»/«спросить» сюда не входят: они обычные блоки для сборки,
    а вот их сообщение (склейка, переменные внутри) остаётся целым куском.
    """
    inside: set[str] = set()

    def walk(block_id: str) -> None:
        if block_id in inside or block_id not in blocks:
            return
        inside.add(block_id)
        for value in (blocks[block_id].get("inputs") or {}).values():
            if isinstance(value, list):
                for part in value:
                    if isinstance(part, str):
                        walk(part)

    for block_id, block in blocks.items():
        if block["opcode"] not in MESSAGE_OPCODES:
            continue
        for value in (block.get("inputs") or {}).values():
            if isinstance(value, list):
                for part in value:
                    if isinstance(part, str):
                        walk(part)
    return inside


def promote_primitives(blocks: dict, skip: set[str]) -> list[str]:
    """Превращает значения-переменные внутри гнёзд в отдельные блоки.

    goboscript (и сам Scratch) хранит чтение переменной не блоком, а значением
    внутри гнезда: [3, [12, "имя", "имя"], [10, ""]]. Пока это значение,
    «третий < минимум» остаётся одним куском. Здесь такие значения становятся
    обычными блоками «переменная», как будто их вытащили из палитры,
    а в гнезде остаётся пустое поле.

    Блоки из skip (сообщения «сказать» и «спросить») не трогаем.
    """
    created: list[str] = []
    for block_id, block in list(blocks.items()):
        if block_id in skip:
            continue
        inputs = block.get("inputs") or {}
        for name, value in list(inputs.items()):
            if not isinstance(value, list) or len(value) < 2:
                continue
            parts = list(value)
            found = False
            for index in range(1, len(parts)):
                part = parts[index]
                if not (isinstance(part, list) and part and part[0] in PRIMITIVES):
                    continue
                new_id = f"$var{len(created) + 1}"
                while new_id in blocks:
                    new_id += "_"
                blocks[new_id] = {
                    "opcode": PRIMITIVES[part[0]][0],
                    "next": None,
                    "parent": None,
                    "inputs": {},
                    "fields": {PRIMITIVES[part[0]][1]: [part[1], part[2] if len(part) > 2 else part[1]]},
                    "shadow": False,
                    "topLevel": True,
                }
                created.append(new_id)
                parts[index] = [10, ""]
                found = True
            if found:
                # если настоящего блока в гнезде не было, оставляем только тень
                inputs[name] = parts if isinstance(parts[1], str) else [1, parts[1]]
    return created


def keep_prefix(blocks: dict) -> list[str]:
    """Цепочка от флажка: показы переменных остаются готовыми, как в оригинале.

    Возвращает блоки, которые не рассыпаем: «когда нажат флажок» и идущие
    сразу за ним «показать переменную»/«скрыть переменную». Последнему
    блоку цепочки обрываем next, чтобы за ним ничего не тянулось.
    """
    keep: list[str] = []
    for block_id, block in blocks.items():
        if not block.get("topLevel") or block["opcode"] != "event_whenflagclicked":
            continue
        chain = [block_id]
        next_id = block.get("next")
        while next_id and blocks.get(next_id, {}).get("opcode") in KEEP_OPCODES:
            chain.append(next_id)
            next_id = blocks[next_id].get("next")
        if len(chain) > 1:
            blocks[chain[-1]].pop("next", None)
            keep.extend(chain)
    return keep


def library_blocks(blocks: dict, scatter: tuple[str, ...] = ()) -> set[str]:
    """Блоки библиотечных функций: те, чьё имя начинается с LIBRARY_PREFIX.

    Вместе с определением забираем прототип и всё тело, чтобы в пазле
    функция осталась собранной целиком. Ребёнок её просто использует.
    """
    keep: set[str] = set()

    def closure(start: str) -> None:
        stack = [start]
        while stack:
            block_id = stack.pop()
            if block_id in keep or block_id not in blocks:
                continue
            block = blocks[block_id]
            if not isinstance(block, dict):
                continue
            keep.add(block_id)
            if block.get("next"):
                stack.append(block["next"])
            for value in (block.get("inputs") or {}).values():
                if isinstance(value, list):
                    for part in value:
                        if isinstance(part, str):
                            stack.append(part)

    for block_id, block in blocks.items():
        if not isinstance(block, dict) or block["opcode"] != "procedures_definition":
            continue
        proto_id = (block.get("inputs") or {}).get("custom_block", [None, None])[1]
        proto = blocks.get(proto_id) if isinstance(proto_id, str) else None
        if not proto:
            continue
        proccode = (proto.get("mutation") or {}).get("proccode", "")
        if not proccode.startswith(LIBRARY_PREFIXES):
            continue
        if proccode.startswith(scatter):
            keep.add(block_id)
            keep.add(proto_id)
            blocks[block_id].pop("next", None)
            continue
        closure(block_id)
    return keep


def chain_height(block_id: str, blocks: dict) -> int:
    """Примерная высота цепочки блоков вместе с вложенными субстеками."""
    total = 0
    current = block_id
    while current:
        block = blocks.get(current)
        if not isinstance(block, dict):
            break
        height = TALL_BLOCKS.get(block["opcode"], 48)
        for name, value in (block.get("inputs") or {}).items():
            if not name.startswith("SUBSTACK"):
                continue
            if not isinstance(value, list) or len(value) < 2:
                continue
            sub = value[1]
            if not isinstance(sub, str) or sub not in blocks:
                continue
            if blocks[sub].get("shadow"):
                continue
            height += chain_height(sub, blocks)
        total += height
        current = block.get("next")
    return total


def scramble(target: dict, scatter: tuple[str, ...] = ()) -> int:
    """Расцепляет блоки одного спрайта и раскладывает их по полю."""
    blocks = target.get("blocks") or {}
    if not blocks:
        return 0

    keep = keep_prefix(blocks)
    library = library_blocks(blocks, scatter)

    # сообщения «сказать» и «спросить» остаются целыми: и сам блок, и всё,
    # что вложено в его сообщение (склейка, переменные внутри склейки)
    inside = message_blocks(blocks)
    whole = inside | {bid for bid, b in blocks.items() if b["opcode"] in MESSAGE_OPCODES}

    # чтение переменных становится отдельными блоками, а не значением в гнезде
    promote_primitives(blocks, whole | library)

    # вынимаем из гнёзд все блоки: и тела условий, и репортёры, и условия.
    # тени (значения по умолчанию в полях) не трогаем — они не блоки для сборки.
    for block_id, block in blocks.items():
        if block_id in whole or block_id in library:
            continue
        inputs = block.get("inputs") or {}
        for name, value in list(inputs.items()):
            if not (isinstance(value, list) and len(value) >= 2 and isinstance(value[1], str)):
                continue
            inner = blocks.get(value[1])
            if inner is None or inner.get("shadow"):
                continue
            if len(value) >= 3:
                inputs[name] = [1, value[2]]   # гнездо остаётся пустым, с подсказкой
            else:
                del inputs[name]               # гнездо остаётся совсем пустым

    # готовую цепочку ставим в левый верхний угол, под ней будет россыпь
    keep_height = 0
    if keep:
        head = blocks[keep[0]]
        head["x"], head["y"] = MARGIN_X, MARGIN_Y
        keep_height = 48 * len(keep) + ROW_GAP

    # библиотечные функции ставим отдельным готовым рядом: их не собирают
    if library:
        library_x = MARGIN_X + LIBRARY_GAP
        library_height = 0
        for block_id, block in blocks.items():
            if block_id not in library or not block.get("topLevel"):
                continue
            block["x"], block["y"] = library_x, MARGIN_Y
            library_height = max(library_height, chain_height(block_id, blocks))
            library_x += LIBRARY_GAP
        keep_height = max(keep_height, library_height + ROW_GAP)

    free = [
        block_id
        for block_id in blocks
        if not blocks[block_id].get("shadow")
        and block_id not in keep
        and block_id not in inside
        and block_id not in library
    ]
    random.shuffle(free)
    for block_id in free:
        block = blocks[block_id]
        block["topLevel"] = True
        block["parent"] = None
        block.pop("next", None)

    # раскладываем рядами, растягивая каждый ряд на всю ширину поля
    sizes = {block_id: block_size(blocks[block_id], blocks) for block_id in free}
    rows: list[list[str]] = []
    row: list[str] = []
    row_width = 0
    for block_id in free:
        width = sizes[block_id][0]
        if row and row_width + width + MIN_GAP > AREA_W:
            rows.append(row)
            row, row_width = [], 0
        row.append(block_id)
        row_width += width + MIN_GAP
    if row:
        rows.append(row)

    y = MARGIN_Y + keep_height
    row_heights = [max(sizes[block_id][1] for block_id in row) for row in rows]
    # ряды растягиваем по высоте поля, но не ближе, чем позволяет самый высокий блок
    step = max(AREA_H / len(rows), max(row_heights) + ROW_GAP)
    for row, height in zip(rows, row_heights):
        total = sum(sizes[block_id][0] for block_id in row)
        free_space = max(0, AREA_W - total)
        gap = free_space / (len(row) + 1) if free_space else MIN_GAP
        x = MARGIN_X
        for block_id in row:
            width = sizes[block_id][0]
            x += gap
            blocks[block_id]["x"] = int(x + random.uniform(0, 8))
            blocks[block_id]["y"] = int(y + random.uniform(0, 10))
            x += width
        y += step

    return len(free)


def make_puzzle(source: Path) -> tuple[Path, int]:
    with zipfile.ZipFile(source) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}

    project = json.loads(entries["project.json"].decode("utf-8"))
    scatter = LIBRARY_TO_SCATTER.get(source.parent.name, ())
    moved = sum(scramble(target, scatter) for target in project["targets"])
    entries["project.json"] = json.dumps(project, ensure_ascii=False).encode("utf-8")

    out = source.with_name(source.stem + SUFFIX + source.suffix)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return out, moved


def main() -> int:
    sources = sorted(path for path in ROOT.rglob("*.sb3") if SUFFIX not in path.stem)
    if not sources:
        print("не нашёл ни одного .sb3", file=sys.stderr)
        return 1

    for source in sources:
        out, moved = make_puzzle(source)
        print(f"{source.relative_to(ROOT)} -> {out.name}  (рассыпано блоков: {moved})")
    print(f"готово: {len(sources)} проект(ов)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
