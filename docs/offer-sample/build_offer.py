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
DOC_TITLE = 'KADO — шведская линия между выдачей и возвратом (образец)'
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
    # Подвал (без личных контактов в публичной версии)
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
# СТРАНИЦА 1 — УЧЁТ ВИДИТ ВХОД И ВЫХОД. ЛИНИЯ ЖИВЁТ МЕЖДУ НИМИ
# ==============================================================================
p1 = new_framed_page(doc, 1)

text_box(p1, 36, 65, 523, 16, 'ШВЕДСКАЯ ЛИНИЯ «УЛЬТРА ВСЁ ВКЛЮЧЕНО» · УРОВЕНЬ УК', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p1, 36, 84, 523, 64,
    'Учёт видит вход и выход.<br/>Линия живёт между ними',
    size=25.5, color='#20382F', bold=True, lh=1.14,
)
text_box(
    p1, 36, 152, 523, 44,
    'Как в сети семейных курортов отличать реальную экономию от «экономии» за счёт пустых лотков — и масштабировать на другие объекты только работающие решения.',
    size=11.1, color='#20382F', lh=1.36,
)
line(p1, 36, 202, W - 36, 202, color=RULE, width=0.7)

text_box(p1, 36, 214, 523, 22, 'Почему сильный учёт всё равно оставляет слепую зону', size=13.2, color='#2B654E', bold=True, lh=1.2)
text_box(
    p1, 36, 240, 523, 68,
    'В крупных сетях с питанием «всё включено» базовый порядок на кухне обычно уже выстроен: 7-дневный цикл меню, детская линия, учёт выдачи и возврата в <b>iiko</b> или весовые станции. Но на шведском столе нет чека гостя — система видит, сколько вынесли и сколько вернули, и <b>не видит, что происходило на самой линии между 07:00 и 10:00</b>.',
    size=10.1, color='#20382F', lh=1.36,
)

# ЦЕНТРАЛЬНАЯ ВИЗУАЛЬНАЯ СХЕМА — ДВА ОДИНАКОВЫХ НУЛЕВЫХ ОСТАТКА (07:00 - 10:00)
card_y = 320
rect(p1, 36, card_y, W - 72, 242, fill=INK, radius=9)
text_box(
    p1, 54, card_y + 15, 382, 22,
    'Один «идеальный ноль» в отчёте — два разных завтрака',
    size=11.6, color='#DCE9A8', bold=True, lh=1.2,
)
pill(p1, 442, card_y + 14, 102, 18, 'Условный пример', bg=INK_CARD, fg_hex='#E7EEE4', size=7.8, bold=False)
text_box(
    p1, 54, card_y + 38, 488, 18,
    'Одинаковая явка, одно и то же блюдо на линии: выдали 100 порций, вернули 0.',
    size=9.3, color='#E7EEE4', lh=1.25,
)

bar_x = 146
bar_w = 260
ticks = [(0, '07:00'), (60, '08:00'), (120, '09:00'), (180, '10:00')]
tick_y = card_y + 64
for mins, lbl in ticks:
    tx = bar_x + bar_w * (mins / 180.0)
    text_box(p1, tx - 18, tick_y, 36, 14, lbl, size=8.0, color='#B8C9BF', lh=1.1, align='center')
    line(p1, tx, tick_y + 15, tx, card_y + 176, color=RULE_DARK, width=0.5)

row1_y = card_y + 86
rect(p1, 52, row1_y, 491, 40, fill=INK_CARD, radius=6)
text_box(p1, 62, row1_y + 7, 78, 14, 'Завтрак А', size=9.8, color='#FFFFFF', bold=True, lh=1.15)
text_box(p1, 62, row1_y + 21, 78, 14, '100 выд. / 0 возв.', size=7.8, color='#B8C9BF', lh=1.15)
w_full_a = bar_w * (179.0 / 180.0)
rect(p1, bar_x, row1_y + 11, w_full_a, 18, fill=LIME, radius=3)
rect(p1, bar_x + w_full_a, row1_y + 11, max(3.0, bar_w - w_full_a), 18, fill=COPPER, radius=1.5)
text_box(p1, bar_x + 8, row1_y + 14, 180, 14, 'Блюдо на линии до 09:59', size=8.4, color='#162821', bold=True, lh=1.1)
text_box(p1, 416, row1_y + 7, 120, 14, 'Пусто: 1 мин', size=9.2, color='#DCE9A8', bold=True, lh=1.15)
text_box(p1, 416, row1_y + 21, 120, 14, 'Попали точно в спрос', size=7.8, color='#E7EEE4', lh=1.15)

row2_y = card_y + 134
rect(p1, 52, row2_y, 491, 40, fill=INK_CARD, stroke=COPPER, stroke_w=0.8, radius=6)
text_box(p1, 62, row2_y + 7, 78, 14, 'Завтрак Б', size=9.8, color='#FFFFFF', bold=True, lh=1.15)
text_box(p1, 62, row2_y + 21, 78, 14, '100 выд. / 0 возв.', size=7.8, color='#B8C9BF', lh=1.15)
w_full_b = bar_w * (140.0 / 180.0)
w_empty_b = bar_w - w_full_b
rect(p1, bar_x, row2_y + 11, w_full_b, 18, fill=LIME, radius=3)
rect(p1, bar_x + w_full_b + 1, row2_y + 11, w_empty_b - 1, 18, fill=COPPER, radius=3)
text_box(p1, bar_x + 8, row2_y + 14, 150, 14, 'Есть до 09:20', size=8.4, color='#162821', bold=True, lh=1.1)
text_box(p1, bar_x + w_full_b + 2, row2_y + 14, w_empty_b - 4, 14, '40 мин', size=8.0, color='#FFFFFF', bold=True, lh=1.1, align='center')
text_box(p1, 416, row2_y + 7, 120, 14, 'Пусто: 40 мин', size=9.2, color='#FAE4B9', bold=True, lh=1.15)
text_box(p1, 416, row2_y + 21, 120, 14, 'Гости без выбора в пик', size=7.8, color='#E7EEE4', lh=1.15)

line(p1, 54, card_y + 188, W - 54, card_y + 188, color=RULE_DARK, width=0.6)
text_box(
    p1, 54, card_y + 197, 488, 38,
    'В сводке оба дня выглядят идеально одинаково. Но если перенести практику Завтрака Б на другие курорты сети — вместо экономии отели получат жалобы семей и рост расхода на соседние позиции.',
    size=9.4, color='#F7F6EF', lh=1.34,
)

# ДВА РИСКА ДЛЯ УК ПЕРЕД СЕЗОНОМ
text_box(p1, 36, 578, 523, 22, 'Что это меняет для управляющей компании перед сезоном', size=13.0, color='#2B654E', bold=True, lh=1.2)

cards_p1 = [
    (
        36, '01 · Ложная экономия на сети',
        'Один курорт снизил затраты на завтрак — но без видимости линии непонятно, там убрали лишний выпуск или недокладывали в пик. Тиражировать такую практику на другие объекты опасно.',
    ),
    (
        304, '02 · Скрытый переток затрат',
        'Когда популярное блюдо на взрослой или детской линии закончилось, гости переходят на более дорогие соседние позиции. Экономия по одной строке может сделать весь завтрак дороже.',
    ),
]
for x, title, body in cards_p1:
    rect(p1, x, 608, 255, 152, fill=PALE, radius=8)
    rect(p1, x + 14, 622, 40, 3.2, fill=GREEN, radius=1.6)
    text_box(p1, x + 14, 633, 227, 24, title, size=10.4, color='#20382F', bold=True, lh=1.2)
    text_box(p1, x + 14, 658, 227, 94, body, size=9.5, color='#20382F', lh=1.35)


# ==============================================================================
# СТРАНИЦА 2 — ЧЕМ НАШ ПОДХОД ОТЛИЧАЕТСЯ ОТ ПРИВЫЧНЫХ СИСТЕМ + РЕШЕНИЕ УК
# ==============================================================================
p2 = new_framed_page(doc, 2)

text_box(p2, 36, 65, 523, 16, 'ЧЕМ НАШ ПОДХОД ОТЛИЧАЕТСЯ ОТ ПРИВЫЧНЫХ ИНСТРУМЕНТОВ', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p2, 36, 84, 523, 36,
    'Не замена учёта, а то, чего он не видит',
    size=22.5, color='#20382F', bold=True, lh=1.15,
)
text_box(
    p2, 36, 121, 523, 34,
    'Мы не предлагаем менять работающие системы. Мы закрываем слепую зону между выдачей и возвратом — без весов и лишней нагрузки на дефицитный персонал кухни.',
    size=10.4, color='#20382F', lh=1.35,
)

rows_p2 = [
    (
        166, 86, PALE, None, '#20382F', '#20382F', '#52665C', 54,
        'Учёт (iiko / iikoKitchen / заборные листы)',
        '<b>Что закрывает:</b> итоговый расход, списания и себестоимость смены.',
        '<b>Ограничение:</b> не видит, в какую минуту блюдо закончилось и как шёл разбор по часам.',
    ),
    (
        262, 94, PALE, None, '#20382F', '#20382F', '#52665C', 54,
        'Станции с весами (вроде «ФотоКассы»)',
        '<b>Что закрывает:</b> точный вес на выносе и возврате, контроль списаний и ХАССП-термометрию.',
        '<b>Ограничение:</b> сотрудник должен проносить каждый лоток через станцию; сама раздача между входом и выходом всё равно за кадром.',
    ),
    (
        366, 114, INK, LIME, '#DCE9A8', '#FFFFFF', '#E7EEE4', 76,
        'Наш подход · наблюдение линии + ваш учёт и PMS',
        '<b>В чём сила:</b> фиксируем доступность и темп разбора на самой линии (например, по периодическим снимкам) без весов и кликов от поваров — и сводим это с расходом из учёта и загрузкой из PMS.',
        '<b>Результат:</b> дополняем действующий учёт живой картиной спроса, не создавая лишней работы кухне.',
    ),
]

for ry, rh, bg, accent, title_col, body1_col, body2_col, b2_off, title, b1, b2 in rows_p2:
    rect(p2, 36, ry, W - 72, rh, fill=bg, radius=8)
    if accent:
        rect(p2, 36, ry + 10, 4.5, rh - 20, fill=accent, radius=2.2)
    text_box(p2, 52, ry + 11, 492, 20, title, size=11.0, color=title_col, bold=True, lh=1.2)
    text_box(p2, 52, ry + 33, 492, 42, b1, size=9.6, color=body1_col, lh=1.32)
    text_box(p2, 52, ry + b2_off, 492, 32, b2, size=9.2, color=body2_col, lh=1.30)

line(p2, 36, 496, W - 36, 496, color=RULE, width=0.7)

text_box(p2, 36, 508, 523, 22, 'Как это меняет решение УК на примере двух курортов', size=13.2, color='#2B654E', bold=True, lh=1.2)
text_box(
    p2, 36, 533, 523, 20,
    'Условный пример: два курорта сети снизили сырьевые затраты на завтрак на сопоставимую величину.',
    size=9.4, color='#52665C', lh=1.25,
)

rect(p2, 36, 560, 254, 200, fill=PALE, stroke=GREEN, stroke_w=0.9, radius=8)
pill(p2, 50, 572, 142, 18, 'Курорт А · можно проверять', bg=GREEN, fg_hex='#FFFFFF', size=8.0, bold=True)
text_box(p2, 50, 597, 226, 20, 'Экономия без потери выбора', size=10.6, color='#20382F', bold=True, lh=1.2)
text_box(
    p2, 50, 620, 226, 94,
    '• Убрали лишний выпуск последней партии перед закрытием.<br/>'
    '• Ключевые блюда оставались на линии почти всю смену (без провалов в пик).<br/>'
    '• Экономия на завтрак перекрывает расходы на сам контроль.',
    size=9.2, color='#20382F', lh=1.36,
)
line(p2, 50, 718, 276, 718, color=RULE, width=0.6)
text_box(
    p2, 50, 724, 226, 30,
    '<b>Решение УК:</b> проверить практику на втором курорте с учётом местных цен и заездов.',
    size=8.8, color='#2B654E', lh=1.28,
)

rect(p2, 305, 560, 254, 200, fill=PALE_WARM, stroke=COPPER, stroke_w=0.9, radius=8)
pill(p2, 319, 572, 152, 18, 'Курорт Б · тиражировать опасно', bg=COPPER, fg_hex='#FFFFFF', size=8.0, bold=True)
text_box(p2, 319, 597, 226, 20, 'Экономия за счёт пустых лотков', size=10.6, color='#20382F', bold=True, lh=1.2)
text_box(
    p2, 319, 620, 226, 94,
    '• Расход упал, но популярные позиции в пик стояли пустыми по 25–40 минут.<br/>'
    '• Гости переключились на более дорогие соседние блюда.<br/>'
    '• Высокий риск падения оценок питания.',
    size=9.2, color='#20382F', lh=1.36,
)
line(p2, 319, 718, 545, 718, color=RULE, width=0.6)
text_box(
    p2, 319, 724, 226, 30,
    '<b>Решение УК:</b> не переносить на сеть; сначала поправить график пополнения на объекте.',
    size=8.8, color='#A64622', lh=1.28,
)


# ==============================================================================
# СТРАНИЦА 3 — ПЕРСПЕКТИВА ДЛЯ СЕТИ, РОЛЬ КАДО И ВСТРЕЧА НА 20 МИНУТ
# ==============================================================================
p3 = new_framed_page(doc, 3)

text_box(p3, 36, 65, 523, 16, 'ПЕРСПЕКТИВА ДЛЯ СЕТИ И БЕЗОПАСНЫЙ СТАРТ', size=8.6, color='#2B654E', bold=True, lh=1.2)
text_box(
    p3, 36, 84, 523, 56,
    'От одного вопроса на объекте —<br/>к «чеку шведского стола» по сети',
    size=21.5, color='#20382F', bold=True, lh=1.18,
)

rect(p3, 36, 150, W - 72, 186, fill=PALE, radius=9)
text_box(p3, 52, 164, 490, 20, 'Ради чего стоит смотреть на эту задачу уже сейчас', size=12.4, color='#20382F', bold=True, lh=1.2)

rect(p3, 52, 192, 236, 128, fill=WHITE, radius=7)
pill(p3, 64, 203, 98, 17, 'Шаг 1 · Один курорт', bg=PALE, fg_hex='#2B654E', size=7.8, bold=True)
text_box(p3, 64, 226, 212, 20, 'Ясность без большого проекта', size=10.2, color='#20382F', bold=True, lh=1.2)
text_box(
    p3, 64, 248, 212, 66,
    'На одном реальном вопросе к сезону проверяем, даёт ли динамика линии новую ценность сверх ваших отчётов и перекрывает ли эффект цену контроля.',
    size=9.0, color='#20382F', lh=1.34,
)

rect(p3, 304, 192, 239, 128, fill=INK, radius=7)
pill(p3, 316, 203, 114, 17, 'Шаг 2 · Масштаб сети', bg=INK_CARD, fg_hex='#DCE9A8', size=7.8, bold=True)
text_box(p3, 316, 226, 215, 20, 'Собственная история спроса', size=10.2, color='#DCE9A8', bold=True, lh=1.2)
text_box(
    p3, 316, 248, 215, 66,
    'Реальная картина выбора по часам и типам заездов (семьи с детьми, группы, высокий и низкий сезон). Планирование меню и стандартов на цифрах.',
    size=9.0, color='#F7F6EF', lh=1.34,
)

pillars = [
    (
        362, '01', 'Работаем поверх ваших текущих систем',
        'КАДО специализируется на автоматизации рабочих процессов и интеграции корпоративных систем. Мы начинаем со штатных отчётов и выгрузок (iiko, 1С, PMS) — без закупки железа, вмешательства в рабочий учёт и лишней нагрузки на кухню.',
    ),
    (
        452, '02', 'Данные, методика и контроль остаются у сети',
        'Мы честно разделяем этап проверки и внедрение. Никаких подписок вслепую и привязки к одному поставщику: если на старте окажется, что вопрос закрывается вашим текущим отчётом без нового наблюдения, мы так и скажем.',
    ),
]
for y, num, title, body in pillars:
    line(p3, 36, y - 10, W - 36, y - 10, color=RULE, width=0.6)
    text_box(p3, 36, y, 34, 24, num, size=14.2, color='#2B654E', bold=True, lh=1.15)
    text_box(p3, 74, y, 485, 20, title, size=11.0, color='#20382F', bold=True, lh=1.2)
    text_box(p3, 74, y + 21, 485, 58, body, size=9.5, color='#20382F', lh=1.35)

rect(p3, 36, 556, W - 72, 206, fill=INK, radius=9)
text_box(
    p3, 54, 574, W - 108, 24,
    'Что разберём за 20 минут на первой встрече',
    size=14.0, color='#DCE9A8', bold=True, lh=1.2,
)
text_box(
    p3, 54, 604, W - 108, 66,
    'Вы называете 1–2 спорных вопроса по программе питания перед сезоном — где сейчас спорят экономика и сервис. Мы вместе раскладываем, что уже вытягивается из ваших текущих систем (iiko, весы, PMS), а где реально остаётся слепая зона на линии.',
    size=10.0, color='#FFFFFF', lh=1.38,
)
line(p3, 54, 678, W - 54, 678, color=RULE_DARK, width=0.6)
text_box(
    p3, 54, 690, W - 108, 56,
    'Итог разговора — ясное решение: стоит ли аккуратно проверить подход на одном курорте или достаточно донастроить текущий отчёт. <b>Готовить выгрузки, цифры и доступы заранее не потребуется.</b>',
    size=9.9, color='#E7EEE4', lh=1.38,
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

# Защита от нейрослопа, комбайна и случайной утечки контактов в публичный Git
for forbidden in (
    'ии-ассистент', 'повысить маржинальность', '16 000', 'две недели',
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
