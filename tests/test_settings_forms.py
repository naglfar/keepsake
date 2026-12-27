"""The dialogs of KWin's effects and scripts."""

from keepsake import settings_forms


def label(text: str) -> str:
    return (
        '<widget class="QLabel" name="x"><property name="text">'
        f"<string>{text}</string></property></widget>"
    )


def control(kind: str, name: str, text: str = "") -> str:
    own = f'<property name="text"><string>{text}</string></property>' if text else ""
    return f'<widget class="{kind}" name="kcfg_{name}">{own}</widget>'


def form(*cells: tuple[int, int, str]) -> str:
    items = "".join(f'<item row="{r}" column="{c}">{w}</item>' for r, c, w in cells)
    return f'<ui><widget class="QWidget"><layout class="QFormLayout">{items}</layout></widget></ui>'


def labels(text: str) -> dict[str, list[str]]:
    return {k: [words[0] for words in c.label] for k, c in settings_forms.read(text).items()}


def test_a_label_beside_the_control():
    slider = control("QSlider", "Strength")
    nested = f"<layout><item>{slider}</item><item>{label('Light')}</item></layout>"
    text = form(
        (0, 0, label("Duration:")), (0, 1, control("QSpinBox", "Duration")),
        (1, 0, label("Strength:")), (1, 1, nested),
        (2, 1, control("QSpinBox", "Unnamed")),
    )  # fmt: skip
    assert labels(text) == {"Duration": ["Duration:"], "Strength": ["Strength:"]}


def test_one_label_for_several_check_boxes():
    text = form(
        (0, 0, label("Dim:")), (0, 1, control("QCheckBox", "Panels", "Panels")),
        (1, 1, control("QCheckBox", "Desktop", "Desktop")),
        (2, 0, label("Wait:")), (2, 1, control("QSpinBox", "Wait")),
        (3, 1, control("QCheckBox", "Log", "Write a log")),
        (4, 0, control("QCheckBox", "Alone", "Alone")),
    )  # fmt: skip
    assert labels(text) == {
        "Panels": ["Dim:", "Panels"], "Desktop": ["Dim:", "Desktop"],
        "Wait": ["Wait:"], "Log": ["Write a log"], "Alone": ["Alone"],
    }  # fmt: skip


def test_a_label_that_names_its_control_and_a_line_with_text():
    text = f"""<ui><widget class="QWidget">
      <widget class="QLabel" name="a"><property name="text">
       <string comment="of a menu">Size</string></property>
       <property name="buddy"><cstring>kcfg_Size</cstring></property></widget>
      {control("QSpinBox", "Size")}{control("QLineEdit", "List", "vlc, xine")}
    </widget></ui>"""
    found = settings_forms.read(text)
    assert found == {"Size": settings_forms.Control((("Size", "of a menu"),))}


def test_what_is_no_dialog():
    assert settings_forms.read("") == settings_forms.read("<ui>") == {}
