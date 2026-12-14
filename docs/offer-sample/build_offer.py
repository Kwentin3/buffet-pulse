from pathlib import Path
import argparse
import html
import re

import fitz
from fontTools.ttLib import TTFont as FontToolsFont
from pypdf import PdfReader


# ==============================================================================
# ОБЕЗЛИЧЕННЫЙ ОБРАЗЕЦ ДЛЯ ПУБЛИЧНОГО РЕВЬЮ
# Именные данные клиента и личные контакты подставляются локально в clients/.
# ==============================================================================
CLIENT_HEADER = 'Для управляющей компании гостиничной сети'
DOC_TITLE = 'KADO — шведская линия: от слепого лага к решениям до готовки'
DOC_DATE = 'Декабрь 2026'
SENDER_FOOTER = 'КАДО · автоматизация рабочих процессов'
CONTACTS_FOOTER = '[Телефон]   ·   [Email]   ·   [Telegram]'


parser = argparse.ArgumentParser()
parser.add_argument(
    '--output',
    type=Path,
    default=Path(__file__).with_name('KADO-Buffet-Sample.pdf'),
)
parser.add_argument(
    '--preview-dir',
    type=Path,
    default=Path(__file__).parent,
)
args = parser.parse_args()
args.output.parent.mkdir(parents=True, exist_ok=True)


def resolve_fonts():
    candidates = [
        (
            Path('/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf'),
            Path('/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf'),
        ),
        (
            Path('C:/Windows/Fonts/segoeui.ttf'),
            Path('C:/Windows/Fonts/segoeuib.ttf'),
        ),
        (
            Path('C:/Windows/Fonts/arial.ttf'),
            Path('C:/Windows/Fonts/arialbd.ttf'),
        ),
    ]
    for reg, bold in candidates:
        if reg.exists() and bold.exists():
            return reg, bold
    raise FileNotFoundError('Не найдены системные TTF-шрифты (NotoSans / Segoe UI / Arial)')


FONT_REG, FONT_BOLD = resolve_fonts()
CMAP = {
    'reg': set(FontToolsFont(str(FONT_REG)).getBestCmap()),
    'bold': set(FontToolsFont(str(FONT_BOLD)).getBestCmap()),
}

# Фирменная палитра KADO (SIFT 2026)
W, H = 595.28, 841.89  # A4 in pt
INK = (0.125, 0.220, 0.184)         # #20382F
INK_DEEP = (0.086, 0.157, 0.129)    # #162821
INK_CARD = (0.161, 0.275, 0.227)    # #29463A
GREEN = (0.169, 0.396, 0.306)       # #2B654E
COPPER = (0.831, 0.384, 0.220)      # #D46238
MUTED = (0.322, 0.400, 0.361)       # #52665C
PAPER = (0.969, 0.965, 0.937)       # #F7F6EF
PALE = (0.906, 0.933, 0.894)        # #E7EEE4
PALE_WARM = (0.965, 0.922, 0.886)   # #F6EBE2
LIME = (0.863, 0.914, 0.659)        # #DCE9A8
RULE = (0.796, 0.839, 0.796)        # #CBD6CB
RULE_DARK = (0.349, 0.486, 0.424)   # #597C6C
WHITE = (1.0, 1.0, 1.0)

FONT_ARCHIVE = fitz.Archive(str(FONT_REG.parent))
BASE_CSS = f"""
@font-face {{
    font-family: "DocFont";
    src: url("{FONT_REG.name}");
    font-weight: normal;
    font-style: normal;
}}
@font-face {{
    font-family: "DocFont";
    src: url("{FONT_BOLD.name}");
    font-weight: bold;
    font-style: normal;
}}
* {{
    font-family: "DocFont";
    margin: 0;
    padding: 0;
}}
p {{
    margin: 0;
}}
"""


def check_glyphs(markup: str):
    visible = html.unescape(re.sub(r'<[^>]*>', '', markup))
    for ch in visible:
        if ch.isspace():
            continue
        code = ord(ch)
        if code not in CMAP['reg'] or code not in CMAP['bold']:
            raise ValueError(f'Отсутствует глиф {ch!r} (U+{code:04X}) в шрифте {FONT_REG.name}')


def rect(page, x, y, w, h, fill=None, stroke=None, stroke_w=0.7, radius=0.0):
    assert 0 <= x and x + w <= W + 0.5 and 0 <= y and y + h <= H + 0.5, (x, y, w, h)
    r = fitz.Rect(x, y, x + w, y + h)
    shape = page.new_shape()
    if radius > 0:
        frac = min(0.5, radius / min(w, h))
        shape.draw_rect(r, radius=frac)
    else:
        shape.draw_rect(r)
    shape.finish(color=stroke, fill=fill, width=stroke_w)
    shape.commit()
    return r


def line(page, x1, y1, x2, y2, color=RULE, width=0.7):
    shape = page.new_shape()
    shape.draw_line(fitz.Point(x1, y1), fitz.Point(x2, y2))
    shape.finish(color=color, width=width)
    shape.commit()


def arrow_right(page, x1, y, x2, color=LIME, width=1.4):
    shape = page.new_shape()
    shape.draw_line(fitz.Point(x1, y), fitz.Point(x2 - 4, y))
    shape.finish(color=color, width=width)
    shape.commit()
    head = page.new_shape()
    head.draw_polyline([
        fitz.Point(x2 - 5, y - 3.5),
        fitz.Point(x2, y),
        fitz.Point(x2 - 5, y + 3.5),
    ])
    head.finish(color=None, fill=color, closePath=True)
    head.commit()


def text_box(page, x, y, w, h, markup, size=11, color='#20382F', bold=False, lh=1.35, align='left'):
    check_glyphs(markup)
    weight = 'bold' if bold else 'normal'
    r = fitz.Rect(x, y, x + w, y + h)
    wrapped = (
        f'<div style="font-size:{size}pt;line-height:{lh};color:{color};'
        f'font-weight:{weight};text-align:{align};">{markup}</div>'
    )
    spare, scale = page.insert_htmlbox(r, wrapped, css=BASE_CSS, archive=FONT_ARCHIVE, scale_low=1.0)
    assert spare >= -0.5 and scale == 1.0, (
        f'Переполнение блока ({x},{y},{w},{h}): spare={spare:.1f}, scale={scale}, text={markup[:80]!r}'
    )
    return y + (h - max(0.0, spare))


def pill(page, x, y, w, h, label, bg, fg_hex, size=8.4, bold=True):
    rect(page, x, y, w, h, fill=bg, radius=h / 2)
    text_box(
        page, x + 2, y + (h - size * 1.25) / 2 - 0.5, w - 4, h,
        label, size=size, color=fg_hex, bold=bold, lh=1.15, align='center',
    )


def draw_kado_mark(page, x, y, size=24.0):
    """Оригинальный фирменный знак KADO (SIFT 2026)."""
    s = size / 60.0
    ox = x - 2.0 * s
    oy = y - 2.0 * s
    teal = (0.075, 0.180, 0.208)    # #132E35
    ivory = (0.969, 0.961, 0.941)   # #F7F5F0
    copper = (0.831, 0.384, 0.220)  # #D46238

    rect(page, x, y, size, size, fill=teal, radius=11.0 * s)
    rect(page, ox + 17.0 * s, oy + 15.0 * s, 7.0 * s, 34.0 * s, fill=ivory, radius=1.5 * s)

    upper = page.new_shape()
    upper.draw_polyline([
        fitz.Point(ox + 26.5 * s, oy + 32.0 * s),
        fitz.Point(ox + 41.0 * s, oy + 15.5 * s),
        fitz.Point(ox + 49.5 * s, oy + 15.5 * s),
        fitz.Point(ox + 34.2 * s, oy + 32.0 * s),
    ])
    upper.finish(color=None, fill=ivory, closePath=True)
    upper.commit()

    lower = page.new_shape()
    lower.draw_polyline([
        fitz.Point(ox + 26.5 * s, oy + 32.0 * s),
        fitz.Point(ox + 35.5 * s, oy + 32.0 * s),
        fitz.Point(ox + 49.5 * s, oy + 48.5 * s),
        fitz.Point(ox + 40.5 * s, oy + 48.5 * s),
    ])
    lower.finish(color=None, fill=copper, closePath=True)
    lower.commit()


def new_framed_page(doc, page_num):
    page = doc.new_page(width=W, height=H)
    rect(page, 0, 0, W, H, fill=PAPER)
    draw_kado_mark(page, 36, 17, size=24.0)
    text_box(
        page, 67, 21, 90, 22,
        '<span style="letter-spacing:1.8pt;">KADO</span>',
        size=13.2, color='#132E35', bold=True, lh=1.1,
    )
    text_box(page, 155, 24, 265, 20, CLIENT_HEADER, size=9.4, color='#20382F', lh=1.1, align='center')
    text_box(page, 425, 24, 134, 20, 'Предложение к обсуждению', size=8.8, color='#52665C', lh=1.1, align='right')
    line(page, 36, 52, W - 36, 52, color=RULE, width=0.7)
    # Подвал (обезличенный для публичного ревью)
    line(page, 36, 778, W - 36, 778, color=RULE, width=0.7)
    text_box(page, 36, 787, 92, 16, DOC_DATE, size=8.4, color='#52665C', lh=1.15)
    text_box(page, 134, 787, 340, 16, SENDER_FOOTER, size=8.4, color='#52665C', lh=1.15)
    text_box(page, 495, 787, 64, 16, f'{page_num:02d} / 03', size=8.4, color='#52665C', bold=True, lh=1.15, align='right')
    text_box(page, 36, 806, 400, 16, CONTACTS_FOOTER, size=8.6, color='#2B654E', lh=1.15)
    return page


doc = fitz.open()
doc.set_metadata({
    'title': DOC_TITLE,
    'author': 'KADO',
    'subject': 'Предложение к обсуждению',
})


# ==============================================================================
# СТРАНИЦА 1 — ПРИНЦИПИАЛЬНАЯ РАЗНИЦА: СЛЕПОЙ ЛАГ МЕЖДУ ВЫНОСОМ И ВОЗВРАТОМ
# ==============================================================================
p1 = new_framed_page(doc, 1)

text_box(p1, 36, 65, 523, 16, 'ШВЕДСКАЯ ЛИНИЯ «УЛЬТРА ВСЁ ВКЛЮЧЕНО» · УРОВЕНЬ УК', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p1, 36, 84, 523, 64,
    'Учёт фиксирует вынос и возврат.<br/>Между ними — слепой лаг',
    size=24.5, color='#20382F', bold=True, lh=1.14,
)
text_box(
    p1, 36, 152, 523, 44,
    'Как сокращать списания до готовки, а не разбирать постфактум — и отличать реальную экономию курорта от «экономии» за счёт пустых лотков.',
    size=11.1, color='#20382F', lh=1.36,
)
line(p1, 36, 202, W - 36, 202, color=RULE, width=0.7)

text_box(p1, 36, 214, 523, 22, 'Почему даже сильный учёт остаётся слепым между пополнениями', size=13.0, color='#2B654E', bold=True, lh=1.2)
text_box(
    p1, 36, 240, 523, 66,
    'В крупных курортных сетях базовый учёт обычно уже выстроен — через <b>iiko</b>, заборные листы или весовые фотостанции. По времени и весу выноса видно, сколько еды ушло в зал и сколько вернулось на списание. Но между этими точками нет замера, <b>с какой скоростью гости разбирают каждое блюдо прямо на раздаче</b>.',
    size=10.1, color='#20382F', lh=1.36,
)

# ЦЕНТРАЛЬНАЯ СХЕМА: ТОЧКА 1 (ВЫНОС) -> [СЛЕПОЙ ЛАГ НА ЛИНИИ] -> ТОЧКА 2 (ВОЗВРАТ)
card_y = 316
rect(p1, 36, card_y, W - 72, 246, fill=INK, radius=9)
text_box(
    p1, 54, card_y + 15, 488, 22,
    'Принципиальная разница: постфактум на весах vs динамика самой линии',
    size=11.6, color='#DCE9A8', bold=True, lh=1.2,
)

box_y = card_y + 46
box_h = 128

# Блок 1: Вынесли в зал
rect(p1, 52, box_y, 128, box_h, fill=INK_CARD, radius=7)
pill(p1, 62, box_y + 11, 92, 16, 'Точка 1 · Вход', bg=INK_DEEP, fg_hex='#B8C9BF', size=7.4, bold=True)
text_box(p1, 62, box_y + 34, 108, 20, 'Вынесли в зал', size=10.2, color='#FFFFFF', bold=True, lh=1.18)
text_box(
    p1, 62, box_y + 56, 108, 62,
    'Фиксируют iiko, заборный лист или весовая станция.',
    size=8.6, color='#E7EEE4', lh=1.32,
)

arrow_right(p1, 183, box_y + box_h / 2, 198, color=LIME, width=1.4)

# Блок 2 (центр, акцент): Слепой лаг — здесь наша сила
rect(p1, 201, box_y, 193, box_h, fill=INK_DEEP, stroke=LIME, stroke_w=1.1, radius=7)
pill(p1, 213, box_y + 11, 169, 16, 'Слепой лаг · наша зона работы', bg=COPPER, fg_hex='#FFFFFF', size=7.4, bold=True)
text_box(p1, 213, box_y + 34, 169, 20, 'Жизнь блюда на линии', size=10.4, color='#DCE9A8', bold=True, lh=1.18)
text_box(
    p1, 213, box_y + 55, 169, 68,
    '• Темп разбора между выносами<br/>'
    '• Когда лоток реально опустел<br/>'
    '• Как реагируют соседние блюда',
    size=8.6, color='#FFFFFF', lh=1.36,
)

arrow_right(p1, 397, box_y + box_h / 2, 412, color=LIME, width=1.4)

# Блок 3: Вернули / списали
rect(p1, 415, box_y, 128, box_h, fill=INK_CARD, radius=7)
pill(p1, 425, box_y + 11, 96, 16, 'Точка 2 · Выход', bg=INK_DEEP, fg_hex='#B8C9BF', size=7.4, bold=True)
text_box(p1, 425, box_y + 34, 108, 20, 'Вернули / списали', size=10.0, color='#FFFFFF', bold=True, lh=1.18)
text_box(
    p1, 425, box_y + 56, 108, 62,
    'Фиксируется постфактум — когда еда уже уехала в списание.',
    size=8.6, color='#E7EEE4', lh=1.32,
)

line(p1, 54, card_y + 188, W - 54, card_y + 188, color=RULE_DARK, width=0.6)
text_box(
    p1, 54, card_y + 197, 488, 40,
    'Учёт и фотовесы разбирают смены, когда еда уже ушла в возврат. Наблюдение за линией позволяет менять объёмы выпуска и меню <b>до готовки</b> — по реальному темпу разбора.',
    size=9.3, color='#F7F6EF', lh=1.34,
)

# ДВА РИСКА ДЛЯ УК ПЕРЕД СЕЗОНОМ
text_box(p1, 36, 578, 523, 22, 'Что это меняет для управляющей компании перед сезоном', size=13.0, color='#2B654E', bold=True, lh=1.2)

cards_p1 = [
    (
        36, '01 · Ложная экономия на сети',
        'Один курорт снизил затраты на завтрак — но без картины между выносами непонятно, там убрали лишний выпуск или лотки просто пустовали в пик. Переносить такую практику на сеть опасно.',
    ),
    (
        304, '02 · Скрытый переток затрат',
        'Когда популярное блюдо на взрослой или детской линии закончилось или ушло из меню, гости могут перейти на более дорогие соседние позиции — экономия по одной строке удорожит весь завтрак.',
    ),
]
for x, title, body in cards_p1:
    rect(p1, x, 608, 255, 152, fill=PALE, radius=8)
    rect(p1, x + 14, 622, 40, 3.2, fill=GREEN, radius=1.6)
    text_box(p1, x + 14, 633, 227, 24, title, size=10.4, color='#20382F', bold=True, lh=1.2)
    text_box(p1, x + 14, 658, 227, 94, body, size=9.4, color='#20382F', lh=1.35)


# ==============================================================================
# СТРАНИЦА 2 — ОТЛИЧИЕ ОТ ПРИВЫЧНЫХ СИСТЕМ + МАСШТАБ + ДВА КУРОРТА
# ==============================================================================
p2 = new_framed_page(doc, 2)

text_box(p2, 36, 65, 523, 16, 'ЧЕМ НАШ ПОДХОД ОТЛИЧАЕТСЯ ОТ ПРИВЫЧНЫХ ИНСТРУМЕНТОВ', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p2, 36, 84, 523, 34,
    'Не замена учёта, а жизнь между пополнениями',
    size=20.5, color='#20382F', bold=True, lh=1.15,
)
text_box(
    p2, 36, 118, 523, 30,
    'Мы не предлагаем менять работающие системы. Мы предлагаем закрыть лаг между выносом и возвратом — без весов и лишних действий от кухни.',
    size=10.2, color='#20382F', lh=1.32,
)

rows_p2 = [
    (
        158, 78, PALE, None, '#20382F', '#20382F', '#52665C', 49,
        'Учёт (iiko / iikoKitchen / заборные листы)',
        '<b>Что закрывает:</b> итоговый расход, списания и себестоимость смены.',
        '<b>Слепой лаг:</b> не показывает, как быстро блюдо разбирали между выносами.',
    ),
    (
        245, 84, PALE, None, '#20382F', '#20382F', '#52665C', 49,
        'Весовые фотостанции (вроде «ФотоКассы»)',
        '<b>Что закрывает:</b> точный вес выноса и возврата, контроль списаний, аналитику по взвешиваниям.',
        '<b>Слепой лаг:</b> по времени выноса видна частота пополнений, но между взвешиваниями нет замера наполненности на линии.',
    ),
    (
        338, 108, INK, LIME, '#DCE9A8', '#FFFFFF', '#E7EEE4', 72,
        'Наш подход · динамика самой линии + ваш учёт и PMS',
        '<b>В чём сила:</b> предлагаем отслеживать темп разбора и доступность блюд прямо на линии (например, по периодическим снимкам) без весов и кликов от поваров — и сводить это с учётом и загрузкой.',
        '<b>Результат:</b> дополняем действующий учёт картиной спроса между пополнениями — без лишней работы кухне.',
    ),
]

for ry, rh, bg, accent, title_col, body1_col, body2_col, b2_off, title, b1, b2 in rows_p2:
    rect(p2, 36, ry, W - 72, rh, fill=bg, radius=8)
    if accent:
        rect(p2, 36, ry + 10, 4.5, rh - 20, fill=accent, radius=2.2)
    text_box(p2, 52, ry + 10, 492, 18, title, size=10.6, color=title_col, bold=True, lh=1.18)
    text_box(p2, 52, ry + 30, 492, 40, b1, size=9.3, color=body1_col, lh=1.30)
    text_box(p2, 52, ry + b2_off, 492, 32, b2, size=9.0, color=body2_col, lh=1.28)

# ПЛАШКА МАСШТАБА ДЛЯ УК (1 сильная честная строка)
rect(p2, 36, 456, W - 72, 36, fill=PALE, stroke=GREEN, stroke_w=0.6, radius=7)
text_box(
    p2, 48, 463, W - 96, 24,
    '<b>Условный масштаб для сети:</b> экономия <b>10 ₽</b> на каждом из 1 000 завтраков в день за 100 дней даёт <b>1 млн ₽</b> (за вычетом цены контроля и при сохранении выбора).',
    size=8.7, color='#20382F', lh=1.26,
)

# ПРИМЕР РЕШЕНИЯ УК (ДВА КУРОРТА)
text_box(p2, 36, 504, 523, 20, 'Как это меняет решение УК на примере двух курортов', size=12.8, color='#2B654E', bold=True, lh=1.2)
text_box(
    p2, 36, 527, 523, 18,
    'Условный пример: оба курорта снизили затраты по одной группе блюд, но итог для сети разный.',
    size=9.2, color='#52665C', lh=1.22,
)

rect(p2, 36, 552, 254, 208, fill=PALE, stroke=GREEN, stroke_w=0.9, radius=8)
pill(p2, 50, 564, 142, 18, 'Курорт А · можно проверять', bg=GREEN, fg_hex='#FFFFFF', size=8.0, bold=True)
text_box(p2, 50, 589, 226, 20, 'Экономия без потери выбора', size=10.4, color='#20382F', bold=True, lh=1.2)
text_box(
    p2, 50, 612, 226, 98,
    '• Уменьшили лишнюю последнюю партию перед закрытием.<br/>'
    '• Ключевые позиции оставались доступны в пик.<br/>'
    '• Итог по всему завтраку на гостя снизился и перекрывает цену контроля.',
    size=9.1, color='#20382F', lh=1.35,
)
line(p2, 50, 716, 276, 716, color=RULE, width=0.6)
text_box(
    p2, 50, 722, 226, 32,
    '<b>Решение УК:</b> проверить практику на втором курорте с учётом местных цен и заездов.',
    size=8.7, color='#2B654E', lh=1.28,
)

rect(p2, 305, 552, 254, 208, fill=PALE_WARM, stroke=COPPER, stroke_w=0.9, radius=8)
pill(p2, 319, 564, 152, 18, 'Курорт Б · тиражировать опасно', bg=COPPER, fg_hex='#FFFFFF', size=8.0, bold=True)
text_box(p2, 319, 589, 226, 20, 'Скрытый переток и пустые лотки', size=10.4, color='#20382F', bold=True, lh=1.2)
text_box(
    p2, 319, 612, 226, 98,
    '• Расход по одной позиции упал, но в пик лоток стоял пустым по 25–40 минут.<br/>'
    '• Вырос разбор соседних более дорогих альтернатив — проверяем переток.<br/>'
    '• Весь завтрак на гостя не стал дешевле.',
    size=9.1, color='#20382F', lh=1.35,
)
line(p2, 319, 716, 545, 716, color=RULE, width=0.6)
text_box(
    p2, 319, 722, 226, 32,
    '<b>Решение УК:</b> не переносить на сеть; сначала поправить график пополнения на объекте.',
    size=8.7, color='#A64622', lh=1.28,
)


# ==============================================================================
# СТРАНИЦА 3 — ИСТОРИЯ -> ПАТТЕРНЫ И РАННИЕ СИГНАЛЫ + РОЛЬ КАДО + 20 МИНУТ
# ==============================================================================
p3 = new_framed_page(doc, 3)

text_box(p3, 36, 65, 523, 16, 'ПЕРСПЕКТИВА ДЛЯ СЕТИ И БЕЗОПАСНЫЙ СТАРТ', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p3, 36, 84, 523, 56,
    'От истории на одном курорте —<br/>к «чеку шведского стола» по сети',
    size=21.5, color='#20382F', bold=True, lh=1.18,
)

rect(p3, 36, 148, W - 72, 198, fill=PALE, radius=9)
text_box(p3, 52, 161, 490, 20, 'Как накапливается эффект: от решений «до готовки» к ранним сигналам', size=11.8, color='#20382F', bold=True, lh=1.2)

rect(p3, 52, 189, 236, 142, fill=WHITE, radius=7)
pill(p3, 64, 199, 134, 17, 'Шаг 1 · История на объекте', bg=PALE, fg_hex='#2B654E', size=7.6, bold=True)
text_box(p3, 64, 221, 212, 20, 'Решения до самой готовки', size=10.1, color='#20382F', bold=True, lh=1.2)
text_box(
    p3, 64, 243, 212, 82,
    'На одном курорте собираем историю наблюдений по сменам. Видим реальный темп разбора, проверяем переток на соседние блюда и корректируем план выпуска заранее — до того как лишнее попадёт в возврат.',
    size=8.8, color='#20382F', lh=1.33,
)

rect(p3, 304, 189, 239, 142, fill=INK, radius=7)
pill(p3, 316, 199, 152, 17, 'Шаг 2 · Паттерны и масштаб сети', bg=INK_CARD, fg_hex='#DCE9A8', size=7.6, bold=True)
text_box(p3, 316, 221, 215, 20, '«Чек» сети и ранние сигналы', size=10.1, color='#DCE9A8', bold=True, lh=1.2)
text_box(
    p3, 316, 243, 215, 82,
    'Когда накоплена статистика по часам и заездам, складываются устойчивые паттерны: УК планирует меню и закупки на цифрах, а кухня получает оперативные подсказки по ходу смены — на базе статистики, а не догадок.',
    size=8.8, color='#F7F6EF', lh=1.33,
)

pillars = [
    (
        370, '01', 'Работаем поверх ваших текущих систем',
        'КАДО специализируется на автоматизации рабочих процессов и интеграции корпоративных систем. Мы начинаем со штатных отчётов и выгрузок (iiko, 1С, PMS) — без закупки железа, вмешательства в рабочий учёт и лишней нагрузки на кухню.',
    ),
    (
        458, '02', 'Данные, методика и контроль остаются у сети',
        'Мы честно разделяем этап проверки и внедрение. Никаких подписок вслепую и привязки к одному поставщику: если на старте окажется, что вопрос закрывается текущими отчётами без нового наблюдения, мы так и скажем.',
    ),
]
for y, num, title, body in pillars:
    line(p3, 36, y - 10, W - 36, y - 10, color=RULE, width=0.6)
    text_box(p3, 36, y, 34, 24, num, size=14.2, color='#2B654E', bold=True, lh=1.15)
    text_box(p3, 74, y, 485, 20, title, size=11.0, color='#20382F', bold=True, lh=1.2)
    text_box(p3, 74, y + 21, 485, 58, body, size=9.4, color='#20382F', lh=1.34)

rect(p3, 36, 560, W - 72, 202, fill=INK, radius=9)
text_box(
    p3, 54, 577, W - 108, 24,
    'Что разберём за 20 минут на первой встрече',
    size=14.0, color='#DCE9A8', bold=True, lh=1.2,
)
text_box(
    p3, 54, 607, W - 108, 66,
    'Вы называете 1–2 спорных вопроса по выпуску или программе питания к сезону. Мы вместе проверяем, закрывают ли их ваши текущие системы (iiko, фотовесы, PMS) достаточно рано, чтобы изменить решение — или между пополнениями действительно не хватает сигнала.',
    size=9.9, color='#FFFFFF', lh=1.37,
)
line(p3, 54, 680, W - 54, 680, color=RULE_DARK, width=0.6)
text_box(
    p3, 54, 692, W - 108, 56,
    'Если текущего учёта достаточно — подскажем, как им воспользоваться. Если нет — договоримся, что проверить на одном курорте и как оценить эффект по затратам на гостя и доступности блюд. <b>Выгрузки и доступы заранее не нужны.</b>',
    size=9.6, color='#E7EEE4', lh=1.36,
)

doc.subset_fonts()
doc.save(str(args.output), garbage=4, deflate=True)
doc.close()

# ==============================================================================
# АВТОПРОВЕРКА PDF, ПРИВАТНОСТИ И РЕНДЕР PNG-ПРЕВЬЮ
# ==============================================================================
reader = PdfReader(args.output)
assert len(reader.pages) == 3, f'Ожидалось 3 страницы, получено {len(reader.pages)}'
for i, page in enumerate(reader.pages, 1):
    assert abs(float(page.mediabox.width) - W) < 0.5 and abs(float(page.mediabox.height) - H) < 0.5, i

check_doc = fitz.open(args.output)
all_text = '\n'.join(p.get_text() for p in check_doc)
assert '\x00' not in all_text and '\ufffd' not in all_text, 'Обнаружены битые глифы в PDF'

# Защита от комбайна, старых артефактов и случайной утечки контактов в публичный Git
for forbidden in (
    'ии-ассистент', '16 000', 'две недели',
    'хищен', 'черновик', 'редакция', 'draft',
):
    assert forbidden not in all_text.lower(), f'Запрещённая строка в публичном PDF: {forbidden}'
assert not re.search(r'\+7\s*\(\d{3}\)', all_text), 'Обнаружен реальный телефон в публичном PDF'
assert '@' not in all_text, 'Обнаружен реальный email в публичном PDF'

args.preview_dir.mkdir(parents=True, exist_ok=True)
for idx in range(3):
    out_png = args.preview_dir / f'page-{idx + 1}.png'
    check_doc[idx].get_pixmap(matrix=fitz.Matrix(1.6, 1.6)).save(out_png)
check_doc.close()

print(f'OK: {len(reader.pages)} страницы A4, {args.output.stat().st_size} байт, шрифт={FONT_REG.name}')
