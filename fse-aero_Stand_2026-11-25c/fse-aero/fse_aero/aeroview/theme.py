"""Farben und Stylesheet des AeroTools - Dark (wirklich schwarz) und Light.

DD-Farben aus dem Logo: Marine #2d3c73, Orange #f29e55. Gut/schlecht
knallig gruen/rot, damit es auf einen Blick klar ist.
"""

from __future__ import annotations

from dataclasses import dataclass

DD_MARINE = "#2d3c73"
DD_ORANGE = "#f29e55"


@dataclass(frozen=True)
class Farben:
    name: str
    grund: str          # Fensterhintergrund
    flaeche: str        # Panels
    karte: str          # Karten, Felder
    karte_hover: str
    linie: str
    linie_stark: str
    text: str
    text_2: str
    text_3: str
    akzent: str         # Auswahl, aktive Elemente
    akzent_text: str    # Text auf Akzent
    marke: str          # zweite Markenfarbe (Diagramme)
    gut: str
    schlecht: str
    warnung: str
    bildgrund: str
    dunkel: bool


DUNKEL = Farben(
    name="dark", grund="#000000", flaeche="#000000", karte="#0d0d0d",
    karte_hover="#161616", linie="#1c1c1c", linie_stark="#2c2c2c",
    text="#ffffff", text_2="#a6a6a6", text_3="#6a6a6a",
    akzent=DD_ORANGE, akzent_text="#000000", marke="#7d8fff",
    gut="#00e676", schlecht="#ff3b30", warnung="#ffc400",
    bildgrund="#000000", dunkel=True)

HELL = Farben(
    name="light", grund="#f4f5f7", flaeche="#ffffff", karte="#ffffff",
    karte_hover="#f2f4f8", linie="#e4e6eb", linie_stark="#cfd3db",
    text="#0e1220", text_2="#5a6070", text_3="#9097a3",
    akzent=DD_MARINE, akzent_text="#ffffff", marke=DD_ORANGE,
    gut="#0fa958", schlecht="#e0342b", warnung="#d99100",
    bildgrund="#eef0f3", dunkel=False)

THEMES = {"dark": DUNKEL, "light": HELL}

SCHRIFT = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", "DejaVu Sans"'


def stylesheet(f: Farben) -> str:
    return f"""
* {{ font-family: {SCHRIFT}; font-size: 13px; color: {f.text}; outline: 0; }}
QMainWindow, QWidget#wurzel {{ background: {f.grund}; }}
QWidget#kopf {{ background: {f.flaeche}; border-bottom: 1px solid {f.linie}; }}
QWidget#panel {{ background: {f.flaeche}; border: 1px solid {f.linie}; border-radius: 14px; }}
QWidget#transparent, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel#titel {{ font-size: 20px; font-weight: 600; letter-spacing: 0.2px; }}
QLabel#untertitel {{ color: {f.text_2}; font-size: 12px; }}
QLabel#abschnitt {{ color: {f.text_3}; font-size: 11px; font-weight: 600; letter-spacing: 1.2px; }}
QLabel#gedaempft {{ color: {f.text_2}; }}
QLabel#leise {{ color: {f.text_3}; font-size: 12px; }}
QLabel#kpi_wert {{ font-size: 24px; font-weight: 600; }}
QLabel#kpi_titel {{ color: {f.text_2}; font-size: 12px; }}
QLabel#kpi_unter {{ color: {f.text_3}; font-size: 11px; }}
QWidget#kpi {{ background: {f.karte}; border: 1px solid {f.linie}; border-radius: 12px; }}
QLabel#gut {{ color: {f.gut}; font-weight: 600; }}
QLabel#schlecht {{ color: {f.schlecht}; font-weight: 600; }}

QPushButton {{ background: {f.karte}; border: 1px solid {f.linie_stark}; border-radius: 9px;
              padding: 7px 14px; font-weight: 500; }}
QPushButton:hover {{ background: {f.karte_hover}; border-color: {f.text_3}; }}
QPushButton:pressed {{ background: {f.linie}; }}
QPushButton#primaer {{ background: {f.akzent}; color: {f.akzent_text}; border: none; font-weight: 600; }}
QPushButton#primaer:hover {{ background: {f.akzent}; }}

QPushButton[segment="true"] {{ background: transparent; border: 1px solid transparent; border-radius: 8px;
              padding: 5px 12px; color: {f.text_2}; font-weight: 500; }}
QPushButton[segment="true"]:hover {{ color: {f.text}; background: {f.karte_hover}; }}
QPushButton[segment="true"]:checked {{ color: {f.text}; background: {f.karte}; border: 1px solid {f.linie_stark}; }}
QPushButton[segment="true"]:disabled {{ color: {f.text_3}; }}
QWidget#segmente {{ background: {f.grund}; border: 1px solid {f.linie}; border-radius: 10px; }}

QPushButton[reiter="true"] {{ background: transparent; border: none; border-bottom: 2px solid transparent;
              border-radius: 0; padding: 10px 4px; margin-right: 18px; color: {f.text_2};
              font-size: 14px; font-weight: 600; }}
QPushButton[reiter="true"]:hover {{ color: {f.text}; }}
QPushButton[reiter="true"]:checked {{ color: {f.text}; border-bottom: 2px solid {f.akzent}; }}

QComboBox {{ background: {f.karte}; border: 1px solid {f.linie_stark}; border-radius: 9px;
            padding: 6px 30px 6px 12px; min-width: 240px; }}
QComboBox:hover {{ border-color: {f.text_3}; }}
QComboBox#schmal {{ min-width: 0px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {f.karte}; border: 1px solid {f.linie_stark};
            selection-background-color: {f.karte_hover}; selection-color: {f.text}; padding: 4px; }}

QListView {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {f.linie_stark}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {f.text_3}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
QSplitter::handle {{ background: transparent; }}

QTableWidget {{ background: transparent; border: none; gridline-color: transparent; }}
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {f.linie}; }}
QTableView#daten {{ background: {f.flaeche}; alternate-background-color: {f.karte}; border: none;
            gridline-color: {f.linie}; selection-background-color: {f.akzent}; selection-color: {f.akzent_text}; }}
QTableView#daten::item {{ padding: 2px 8px; }}
QTableView#daten QHeaderView::section {{ background: {f.flaeche}; color: {f.text_2}; padding: 5px 8px;
            border-bottom: 1px solid {f.linie_stark}; border-right: 1px solid {f.linie}; }}
QListWidget::indicator {{ width: 14px; height: 14px; border: 1px solid {f.linie_stark}; border-radius: 4px;
            background: {f.karte}; }}
QListWidget::indicator:checked {{ background: {f.akzent}; border-color: {f.akzent}; }}
QHeaderView {{ background: transparent; border: none; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {f.text_3}; border: none;
            border-bottom: 1px solid {f.linie_stark}; padding: 4px 6px; font-size: 11px; font-weight: 600; }}
QWidget#hilfekarte {{ background: {f.karte}; border: 1px solid {f.linie_stark}; border-radius: 18px; }}
QLabel#taste {{ background: {f.grund}; border: 1px solid {f.linie_stark}; border-bottom: 3px solid {f.linie_stark};
            border-radius: 7px; padding: 3px 10px; font-weight: 600; min-width: 14px; qproperty-alignment: AlignCenter; }}
QToolTip {{ background: {f.karte}; color: {f.text}; border: 1px solid {f.linie_stark}; padding: 6px; border-radius: 6px; }}
QTextBrowser {{ background: transparent; border: none; color: {f.text_2}; }}
QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {f.karte}; border: 1px solid {f.linie_stark};
            border-radius: 8px; padding: 5px 8px; selection-background-color: {f.akzent};
            selection-color: {f.akzent_text}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {f.akzent}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button,
QDoubleSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {f.linie_stark};
            background: {f.karte}; }}
QCheckBox::indicator:checked {{ background: {f.akzent}; border-color: {f.akzent}; }}
QPlainTextEdit {{ background: {f.karte}; border: 1px solid {f.linie}; border-radius: 10px;
            color: {f.text_2}; font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono"; font-size: 11px; }}
QProgressBar {{ background: {f.karte}; border: 1px solid {f.linie}; border-radius: 6px; height: 12px;
            text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {f.akzent}; border-radius: 5px; }}
QPushButton:disabled {{ color: {f.text_3}; border-color: {f.linie}; }}
QPushButton#primaer:disabled {{ background: {f.linie_stark}; color: {f.text_3}; }}
QWidget#vergleichsleiste {{ background: {f.karte}; border: 1px solid {f.marke}; border-radius: 10px; }}
QLabel#vergleichstext {{ font-size: 13px; }}
"""
