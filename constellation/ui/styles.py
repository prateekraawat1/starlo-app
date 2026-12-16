"""QSS stylesheet tokens and rules for the Frosted Nocturne Glass launcher."""
from __future__ import annotations

LAUNCHER_STYLESHEET = """
QLabel {
    color: #f5f7ff;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    background: transparent;
}
#TrafficClose {
    background: #ff5f57;
    border: 1px solid rgba(0, 0, 0, 45);
    border-radius: 6px;
}
#TrafficClose:hover { background: #ff7a73; }
#TrafficClose:focus { border: 1.5px solid #ffd2cf; }
#TrafficMin {
    background: #febc2e;
    border: 1px solid rgba(0, 0, 0, 45);
    border-radius: 6px;
}
#TrafficMin:hover { background: #ffd05c; }
#TrafficMin:focus { border: 1.5px solid #fff0b8; }
#SegmentedShell {
    background: rgba(255, 255, 255, 14);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 10px;
}
#SegmentTab {
    background: transparent;
    border: 1.5px solid transparent;
    border-radius: 7px;
    color: rgba(220, 230, 252, 185);
    font-size: 12px;
    font-weight: 600;
    padding: 4px 13px;
}
#SegmentTab:hover {
    color: #ffffff;
}
#SegmentTab:checked {
    background: rgba(255, 255, 255, 34);
    color: #ffffff;
}
#SegmentTab:focus {
    border: 1.5px solid #74aeff;
}
#ThemeToggleBtn {
    background: rgba(255, 255, 255, 16);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 10px;
    color: #dbe6ff;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 10px;
}
#ThemeToggleBtn:hover {
    background: rgba(255, 255, 255, 30);
    color: #ffffff;
}
#ThemeToggleBtn:focus {
    border: 1.5px solid #74aeff;
}
#StatusPill {
    background: rgba(94, 158, 255, 38);
    border: 1px solid rgba(118, 176, 255, 85);
    border-radius: 10px;
    color: #b4d2ff;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 10px;
}
#StatusPill[connected="true"] {
    background: rgba(48, 209, 88, 34);
    border: 1px solid rgba(48, 209, 88, 95);
    color: #7ef0a2;
}
#StatusPill[tone="error"] {
    background: rgba(255, 69, 58, 34);
    border: 1px solid rgba(255, 92, 82, 110);
    color: #ffb2ad;
}
#HeroTitle {
    font-size: 21px;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: -0.2px;
}
#HeroSubtitle {
    font-size: 12.5px;
    color: rgba(220, 230, 250, 205);
    line-height: 1.35;
}
#MaterialCard {
    background: rgba(255, 255, 255, 13);
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 15px;
}
#CardTitle {
    font-size: 13.5px;
    font-weight: 600;
    color: #f8faff;
}
#CardSubtitle {
    font-size: 11.5px;
    color: rgba(208, 220, 246, 190);
}
#FieldLabel {
    font-size: 11.5px;
    font-weight: 600;
    color: rgba(222, 232, 250, 210);
}
#GlassInput {
    background: rgba(10, 12, 20, 180);
    border: 1px solid rgba(255, 255, 255, 30);
    border-radius: 10px;
    color: #f4f7ff;
    font-size: 12.5px;
    padding: 8px 11px;
    selection-background-color: #2f7dff;
}
#GlassInput:focus {
    border: 1.5px solid #5298ff;
    background: rgba(12, 16, 28, 220);
}
#GlassCombo {
    background: rgba(10, 12, 20, 180);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 9px;
    color: #eef3ff;
    font-size: 12px;
    padding: 5px 10px;
}
#GlassCombo:focus {
    border: 1.5px solid #5298ff;
}
#GlassCombo::drop-down { border: none; width: 18px; }
#GlassCombo QAbstractItemView {
    background: #171b29;
    color: #eef3ff;
    selection-background-color: #2c6ef2;
    border: 1px solid rgba(255, 255, 255, 34);
}
#GlassSlider::groove:horizontal {
    height: 5px;
    background: rgba(255, 255, 255, 24);
    border-radius: 2px;
}
#GlassSlider::sub-page:horizontal {
    background: #3584ff;
    border-radius: 2px;
}
#GlassSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: #f5f8ff;
    border: 1px solid rgba(40, 108, 240, 180);
}
#GlassSlider::handle:horizontal:focus {
    border: 2px solid #74aeff;
    background: #ffffff;
}
#PresetChip {
    background: rgba(255, 255, 255, 14);
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 9px;
    color: #e4ecff;
    font-size: 11.5px;
    font-weight: 600;
    padding: 7px 10px;
    text-align: left;
}
#PresetChip:hover { background: rgba(255, 255, 255, 26); }
#PresetChip:focus { border: 1.5px solid #74aeff; }
#PresetChip:checked {
    background: rgba(58, 134, 255, 78);
    border: 1px solid rgba(115, 174, 255, 185);
    color: #ffffff;
}
#InlinePillBtn, #GhostButton {
    background: rgba(255, 255, 255, 18);
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 9px;
    color: #e4ecff;
    font-size: 11.5px;
    font-weight: 600;
    padding: 6px 11px;
}
#InlinePillBtn:hover, #GhostButton:hover {
    background: rgba(255, 255, 255, 30);
}
#InlinePillBtn:focus, #GhostButton:focus {
    border: 1.5px solid #74aeff;
}
#InlinePillBtn:disabled, #GhostButton:disabled {
    color: rgba(220, 230, 252, 110);
}
#LinkButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: #8cc0ff;
    font-size: 11.5px;
    font-weight: 600;
    padding: 2px 6px;
}
#LinkButton:hover { color: #b8d8ff; }
#LinkButton:focus { border: 1px solid #74aeff; }
#LinkButton:disabled { color: rgba(140, 192, 255, 110); }
#GlassCheck {
    color: rgba(226, 234, 252, 225);
    font-size: 11.5px;
    spacing: 7px;
}
#GlassCheck::indicator {
    width: 15px;
    height: 15px;
    border-radius: 5px;
    border: 1px solid rgba(255, 255, 255, 65);
    background: rgba(10, 12, 20, 170);
}
#GlassCheck::indicator:checked {
    background: #2f7dff;
    border-color: #69a5ff;
}
#GlassCheck::indicator:focus {
    border: 1.5px solid #8fc1ff;
}
#FeedbackBanner {
    background: rgba(88, 148, 255, 28);
    border: 1px solid rgba(112, 168, 255, 72);
    border-radius: 11px;
    color: #d6e7ff;
    font-size: 12px;
    padding: 9px 12px;
}
#FeedbackBanner[tone="success"] {
    background: rgba(48, 209, 88, 26);
    border-color: rgba(48, 209, 88, 88);
    color: #a4f7bc;
}
#FeedbackBanner[tone="error"] {
    background: rgba(255, 69, 58, 30);
    border-color: rgba(255, 92, 82, 95);
    color: #ffb8b3;
}
#SecondaryButton {
    background: rgba(255, 255, 255, 18);
    border: 1px solid rgba(255, 255, 255, 32);
    border-radius: 12px;
    color: #eef3ff;
    font-size: 13px;
    font-weight: 600;
    padding: 0 15px;
}
#SecondaryButton:hover { background: rgba(255, 255, 255, 30); }
#SecondaryButton:focus { border: 1.5px solid #74aeff; }
#SecondaryButton:disabled { color: rgba(230, 238, 255, 120); }
#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3d8dff, stop:1 #1a5cff);
    border: 1px solid rgba(135, 188, 255, 115);
    border-radius: 12px;
    color: #ffffff;
    font-size: 13.5px;
    font-weight: 700;
    padding: 0 18px;
}
#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #529aff, stop:1 #286aff);
}
#PrimaryButton:focus {
    border: 1.5px solid #b3d4ff;
}
#PrimaryButton:disabled {
    background: rgba(48, 108, 225, 115);
    color: rgba(255, 255, 255, 175);
}
#FooterHint {
    font-size: 11px;
    color: rgba(205, 218, 244, 195);
}
#HotkeyHint {
    font-size: 10.5px;
    color: rgba(188, 204, 236, 150);
}
#FooterArt {
    background: transparent;
    border-radius: 6px;
}
#NowPlayingCard {
    background: rgba(255, 255, 255, 11);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 13px;
}
#CustomizeScroll, #CustomizeScroll > QWidget, #CustomizeContent {
    background: transparent;
    border: none;
}
#CustomizeScroll QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 0 4px 2px;
}
#CustomizeScroll QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 48);
    border-radius: 3px;
    min-height: 28px;
}
#CustomizeScroll QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 88);
}
#CustomizeScroll QScrollBar::add-line:vertical,
#CustomizeScroll QScrollBar::sub-line:vertical,
#CustomizeScroll QScrollBar::add-page:vertical,
#CustomizeScroll QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}
"""

LIGHT_LAUNCHER_STYLESHEET = """
QLabel {
    color: #162038;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    background: transparent;
}
#TrafficClose {
    background: #ff5f57;
    border: 1px solid rgba(0, 0, 0, 35);
    border-radius: 6px;
}
#TrafficClose:hover { background: #ff7a73; }
#TrafficClose:focus { border: 1.5px solid #b5241c; }
#TrafficMin {
    background: #febc2e;
    border: 1px solid rgba(0, 0, 0, 35);
    border-radius: 6px;
}
#TrafficMin:hover { background: #ffd05c; }
#TrafficMin:focus { border: 1.5px solid #996a00; }
#SegmentedShell {
    background: rgba(20, 35, 72, 16);
    border: 1px solid rgba(20, 35, 72, 24);
    border-radius: 10px;
}
#SegmentTab {
    background: transparent;
    border: 1.5px solid transparent;
    border-radius: 7px;
    color: rgba(24, 38, 72, 190);
    font-size: 12px;
    font-weight: 600;
    padding: 4px 13px;
}
#SegmentTab:hover { color: #0e172c; }
#SegmentTab:checked {
    background: rgba(255, 255, 255, 235);
    border: 1px solid rgba(20, 35, 72, 22);
    color: #102042;
}
#SegmentTab:focus { border: 1.5px solid #2b75ff; }
#ThemeToggleBtn {
    background: rgba(255, 255, 255, 200);
    border: 1px solid rgba(20, 35, 72, 34);
    border-radius: 10px;
    color: #1b2c52;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 10px;
}
#ThemeToggleBtn:hover {
    background: #ffffff;
    color: #0b152b;
}
#ThemeToggleBtn:focus { border: 1.5px solid #2b75ff; }
#StatusPill {
    background: rgba(46, 118, 255, 28);
    border: 1px solid rgba(46, 118, 255, 85);
    border-radius: 10px;
    color: #174aa8;
    font-size: 11px;
    font-weight: 600;
    padding: 3px 10px;
}
#StatusPill[connected="true"] {
    background: rgba(34, 178, 76, 30);
    border: 1px solid rgba(34, 178, 76, 95);
    color: #0c6e2b;
}
#StatusPill[tone="error"] {
    background: rgba(220, 48, 42, 28);
    border: 1px solid rgba(220, 48, 42, 90);
    color: #a11712;
}
#HeroTitle {
    font-size: 21px;
    font-weight: 700;
    color: #111b33;
    letter-spacing: -0.2px;
}
#HeroSubtitle {
    font-size: 12.5px;
    color: rgba(26, 40, 74, 210);
    line-height: 1.35;
}
#MaterialCard {
    background: rgba(255, 255, 255, 190);
    border: 1px solid rgba(24, 42, 86, 26);
    border-radius: 15px;
}
#CardTitle {
    font-size: 13.5px;
    font-weight: 600;
    color: #111b33;
}
#CardSubtitle {
    font-size: 11.5px;
    color: rgba(36, 52, 92, 190);
}
#FieldLabel {
    font-size: 11.5px;
    font-weight: 600;
    color: #20315a;
}
#GlassInput {
    background: rgba(255, 255, 255, 225);
    border: 1px solid rgba(24, 42, 86, 36);
    border-radius: 10px;
    color: #111b33;
    font-size: 12.5px;
    padding: 8px 11px;
    selection-background-color: #2f7dff;
}
#GlassInput:focus {
    border: 1.5px solid #2b75ff;
    background: #ffffff;
}
#GlassCombo {
    background: rgba(255, 255, 255, 225);
    border: 1px solid rgba(24, 42, 86, 36);
    border-radius: 9px;
    color: #111b33;
    font-size: 12px;
    padding: 5px 10px;
}
#GlassCombo:focus { border: 1.5px solid #2b75ff; }
#GlassCombo::drop-down { border: none; width: 18px; }
#GlassCombo QAbstractItemView {
    background: #ffffff;
    color: #111b33;
    selection-background-color: #2c6ef2;
    selection-color: #ffffff;
    border: 1px solid rgba(24, 42, 86, 36);
}
#GlassSlider::groove:horizontal {
    height: 5px;
    background: rgba(24, 42, 86, 26);
    border-radius: 2px;
}
#GlassSlider::sub-page:horizontal {
    background: #2f7dff;
    border-radius: 2px;
}
#GlassSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
    background: #ffffff;
    border: 1.5px solid #2c6ef2;
}
#GlassSlider::handle:horizontal:focus {
    border: 2px solid #1652cc;
}
#PresetChip {
    background: rgba(255, 255, 255, 200);
    border: 1px solid rgba(24, 42, 86, 28);
    border-radius: 9px;
    color: #172546;
    font-size: 11.5px;
    font-weight: 600;
    padding: 7px 10px;
    text-align: left;
}
#PresetChip:hover { background: #ffffff; }
#PresetChip:focus { border: 1.5px solid #2b75ff; }
#PresetChip:checked {
    background: rgba(47, 125, 255, 42);
    border: 1.5px solid #2b75ff;
    color: #0c2254;
}
#InlinePillBtn, #GhostButton {
    background: rgba(255, 255, 255, 205);
    border: 1px solid rgba(24, 42, 86, 32);
    border-radius: 9px;
    color: #18274a;
    font-size: 11.5px;
    font-weight: 600;
    padding: 6px 11px;
}
#InlinePillBtn:hover, #GhostButton:hover { background: #ffffff; }
#InlinePillBtn:focus, #GhostButton:focus { border: 1.5px solid #2b75ff; }
#InlinePillBtn:disabled, #GhostButton:disabled {
    color: rgba(24, 39, 74, 100);
}
#LinkButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: #1d64dc;
    font-size: 11.5px;
    font-weight: 600;
    padding: 2px 6px;
}
#LinkButton:hover { color: #0e46b0; }
#LinkButton:focus { border: 1px solid #2b75ff; }
#LinkButton:disabled { color: rgba(29, 100, 220, 100); }
#GlassCheck {
    color: #1b294d;
    font-size: 11.5px;
    spacing: 7px;
}
#GlassCheck::indicator {
    width: 15px;
    height: 15px;
    border-radius: 5px;
    border: 1px solid rgba(24, 42, 86, 75);
    background: rgba(255, 255, 255, 225);
}
#GlassCheck::indicator:checked {
    background: #2f7dff;
    border-color: #1f64dc;
}
#GlassCheck::indicator:focus { border: 1.5px solid #2b75ff; }
#FeedbackBanner {
    background: rgba(47, 125, 255, 24);
    border: 1px solid rgba(47, 125, 255, 72);
    border-radius: 11px;
    color: #16449c;
    font-size: 12px;
    padding: 9px 12px;
}
#FeedbackBanner[tone="success"] {
    background: rgba(34, 178, 76, 24);
    border-color: rgba(34, 178, 76, 85);
    color: #0b6627;
}
#FeedbackBanner[tone="error"] {
    background: rgba(220, 48, 42, 24);
    border-color: rgba(220, 48, 42, 85);
    color: #9e1712;
}
#SecondaryButton {
    background: rgba(255, 255, 255, 215);
    border: 1px solid rgba(24, 42, 86, 36);
    border-radius: 12px;
    color: #162445;
    font-size: 13px;
    font-weight: 600;
    padding: 0 15px;
}
#SecondaryButton:hover { background: #ffffff; }
#SecondaryButton:focus { border: 1.5px solid #2b75ff; }
#SecondaryButton:disabled { color: rgba(22, 36, 69, 100); }
#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3d8dff, stop:1 #1a5cff);
    border: 1px solid rgba(18, 78, 210, 120);
    border-radius: 12px;
    color: #ffffff;
    font-size: 13.5px;
    font-weight: 700;
    padding: 0 18px;
}
#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #529aff, stop:1 #286aff);
}
#PrimaryButton:focus { border: 1.5px solid #1348bd; }
#PrimaryButton:disabled {
    background: rgba(48, 108, 225, 115);
    color: rgba(255, 255, 255, 195);
}
#FooterHint {
    font-size: 11px;
    color: rgba(24, 38, 72, 210);
}
#HotkeyHint {
    font-size: 10.5px;
    color: rgba(36, 52, 92, 165);
}
#FooterArt {
    background: transparent;
    border-radius: 6px;
}
#NowPlayingCard {
    background: rgba(255, 255, 255, 185);
    border: 1px solid rgba(24, 42, 86, 26);
    border-radius: 13px;
}
#CustomizeScroll, #CustomizeScroll > QWidget, #CustomizeContent {
    background: transparent;
    border: none;
}
#CustomizeScroll QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 0 4px 2px;
}
#CustomizeScroll QScrollBar::handle:vertical {
    background: rgba(24, 42, 86, 58);
    border-radius: 3px;
    min-height: 28px;
}
#CustomizeScroll QScrollBar::handle:vertical:hover {
    background: rgba(24, 42, 86, 98);
}
#CustomizeScroll QScrollBar::add-line:vertical,
#CustomizeScroll QScrollBar::sub-line:vertical,
#CustomizeScroll QScrollBar::add-page:vertical,
#CustomizeScroll QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}
"""


def get_launcher_stylesheet(theme: str) -> str:
    """Return the QSS stylesheet for 'dark' or 'light' Frosted Nocturne Glass mode."""
    return LIGHT_LAUNCHER_STYLESHEET if theme == "light" else LAUNCHER_STYLESHEET
