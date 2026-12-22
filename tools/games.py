"""Which game the message tools work on: San6 (MESSAGE.S6) by default, San5 (MESSAGE.S5) with
SANGOTW_GAME=san5 in the environment, San4 (MESSAGE.S4) with SANGOTW_GAME=san4. tools/build_message.py, msg_batch.py and line_caps.py read their
paths, 外字 and name-slot kinds from the profile chosen here, so one pipeline serves both games.

  SANGOTW_GAME=san5 python3 -I tools/msg_batch.py status"""
import os
from types import SimpleNamespace
from jptable import PROPER_NOUNS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'tools', 'data')


def _gaiji_san6():
    import codetable
    return codetable.gaiji()


def _gaiji_san5():
    rows = [l.split('\t') for l in open(os.path.join(DATA, 'san5_gaiji.tsv'), encoding='utf-8').read().splitlines()[1:]]
    return {int(r[0], 16): r[1] for r in rows}


PROFILES = {
    'san6': SimpleNamespace(
        name='san6', src=os.path.join(ROOT, 'original', 'San6WPK', 'MESSAGE.S6'),
        tc_dir='message_tc', parts='message_parts.tsv', caps='line_caps.tsv', batches='message_batches.tsv',
        out=os.path.join(ROOT, 'work', 'msg_batches'), speakers=os.path.join(ROOT, 'work', 'jp', 'event_speakers.tsv'),
        gaiji=_gaiji_san6, names=(PROPER_NOUNS,),
        slot_kinds=[(range(0x01, 0x0B), '武將'), (range(0x0B, 0x15), '都市'), (range(0x15, 0x1F), '勢力'),
                    (range(0x1F, 0x20), '皇帝'), (range(0x29, 0x2C), '寶物'), (range(0x33, 0x34), '將軍號'),
                    (range(0x3D, 0x3E), '官爵'), (range(0x47, 0x48), '州'), (range(0x51, 0x52), '地名')],
        attrs={'65': '名稱（人是姓名，勢力是君主）', '66': '另一種名稱（人是姓加字，勢力是國號）', 'bf': '字'}),
    'san5': SimpleNamespace(
        name='san5', src=os.path.join(ROOT, 'original', 'San5WPK', 'MESSAGE.S5'),
        tc_dir='san5_message_tc', parts='san5_message_parts.tsv', caps='san5_line_caps.tsv',
        batches='san5_message_batches.tsv', out=os.path.join(ROOT, 'work', 'san5_msg_batches'), speakers=None,
        gaiji=_gaiji_san5, names=('san5_names.tsv', PROPER_NOUNS),
        # {01:c8} .. {0a:c8} people (01 is usually the player's ruler), {14:c8} {15:c8} cities
        slot_kinds=[(range(0x01, 0x0B), '武將'), (range(0x14, 0x1E), '都市')],
        attrs={'c8': '姓名（人）或名稱（都市）'},
        # a part mixes prompts, face dialogs and 8-line descriptions: caps per scope and window kind
        caps_by_box=True,
        # the face dialog's balloon holds 15 full-width cells (user, 2026-12-12: 桃園結義's 「為這個國家帶來
        # 真正的太平嗎……」 is the widest it shows); a message whose Japanese fits in it gets no wider line
        balloon=15,
        exe=SimpleNamespace(tsv='san5_exe_tc.tsv', text=(0x1000, 0xAA000), names='san5_names')),
    # San4's engine is San5's (docs/notes/san4pk-survey.md); its MESSAGE.S4 has no record count and no 01 22
    'san4': SimpleNamespace(
        name='san4', src=os.path.join(ROOT, 'original', 'San4WPK', 'MESSAGE.S4'),
        tc_dir='san4_message_tc', parts='san4_message_parts.tsv', caps='san4_line_caps.tsv',
        batches='san4_message_batches.tsv', out=os.path.join(ROOT, 'work', 'san4_msg_batches'), speakers=None,
        gaiji=_gaiji_san5, names=('san4_names.tsv', 'san5_names.tsv', PROPER_NOUNS),
        slot_kinds=[(range(0x01, 0x0B), '武將'), (range(0x0B, 0x15), '都市')],
        attrs={'64': '姓名（人）或名稱（都市）', '32': '另一種名稱（只見於「…の捜索」「…の情報収集」，推測是派去的地點）'},
        # one window per part or scope: a 3-line biography sits in the same 4-line box as a 4-line one
        caps_by_scope=True,
        exe=SimpleNamespace(tsv='san4_exe_tc.tsv', text=(0x1000, 0xD42A3), names='san4_names'),
        msg='msg4'),
}
# PREMSG.S4: San4's endings (one part, read before the game starts), with San4's names and rules
PROFILES['san4pre'] = SimpleNamespace(**{**vars(PROFILES['san4']),
    'name': 'san4pre', 'src': os.path.join(ROOT, 'original', 'San4WPK', 'PREMSG.S4'),
    'tc_dir': 'san4_premsg_tc', 'parts': 'san4_premsg_parts.tsv', 'caps': 'san4_premsg_caps.tsv',
    'batches': 'san4_premsg_batches.tsv', 'out': os.path.join(ROOT, 'work', 'san4_premsg_batches')})


def current():
    return PROFILES[os.environ.get('SANGOTW_GAME', 'san6')]


def msg():
    """The module that reads the current game's MESSAGE file: msg (San5, San6) or msg4 (San4)."""
    import importlib
    return importlib.import_module(getattr(current(), 'msg', 'msg'))
