"""Rules every Chinese string must meet, shared by the exe-string and resource builds.
  digits  no full-width digits (docs/translation-style.md rule 7)
  terms   no Japanese form that tools/data/term_decisions.tsv replaced (兵糧 → 軍糧, 出陣 → 上陣 ...);
          only forms written in kanji, and not 夢 or 情報, which Chinese also uses in other senses
          (情報 is the ruler's intelligence attribute and 敵人的情報), plus the Chinese spellings
          earlier drafts used before a decision (陷坑, 先制弓箭, 假撤退, 本據, 虛報)"""
import os, re

DATA = os.path.join(os.path.dirname(__file__), 'data')
FULL_DIGIT = re.compile('[０-９]')
KANA = re.compile('[぀-ヿｦ-ﾟ]')
NOT_CHECKED = {'夢', '情報', '決定'}
SUPERSEDED = ['陷坑', '先制弓箭', '假撤退', '本據', '虛報']  # not 狀態 (狀態列) or 誘敵 (以誘敵追擊)


def rejected_terms(path=os.path.join(DATA, 'term_decisions.tsv')):
    rows = [l.split('\t') for l in open(path, encoding='utf-8').read().splitlines()[1:] if l]
    return sorted({jp for jp, tc, *_ in rows if jp != tc and not KANA.search(jp) and jp not in NOT_CHECKED
                   and re.fullmatch('[一-鿿]+', jp)})


REJECTED = rejected_terms() + SUPERSEDED


def problems(tc):
    out = [f'full-width digit {d}' for d in sorted(set(FULL_DIGIT.findall(tc)))]
    return out + [f'rejected term {t}' for t in REJECTED if t in tc]
