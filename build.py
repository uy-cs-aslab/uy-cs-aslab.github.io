#!/usr/bin/env python3
"""研究室HPの生成スクリプト。

  data/researchmap/<ID>/*.json … researchmap から取得した教員の業績（scripts/fetch_researchmap.py）
  content/*.yaml               … 手で書く情報（サイト設定・メンバー・トピックス・プロジェクト・研究室紹介）
  templates/*.html             … Jinja2 テンプレート
  assets/                      … CSS / JS / 画像

  → _site/ に出力する。

使い方:  python build.py
"""
from __future__ import annotations

import datetime as dt
import html
import json
import pathlib
import re
import shutil
from collections import OrderedDict

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

try:  # 日本語の文節区切り（改行位置の調整）に使う
    import budoux
    _BUDOUX = budoux.load_default_japanese_parser()
except ImportError:  # 無くてもビルドは通る（改行調整なし）
    _BUDOUX = None

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data" / "researchmap"
CONTENT = ROOT / "content"
OUT = ROOT / "_site"
LANGS = ["ja"]

CATEGORIES = OrderedDict([
    ("journal", {"ja": "論文誌", "long_ja": "原著論文（論文誌）"}),
    ("chapter", {"ja": "Book Chapter", "long_ja": "原著論文（Book Chapter）"}),
    ("intl_reviewed", {"ja": "国際会議（査読付）", "long_ja": "国際会議（査読付き論文）"}),
    ("intl_other", {"ja": "国際会議（その他）", "long_ja": "国際会議（その他）"}),
    ("research_meeting", {"ja": "研究会", "long_ja": "国内発表（研究会）"}),
    ("domestic", {"ja": "国内学会", "long_ja": "国内発表（国内学会）"}),
    ("books", {"ja": "書籍", "long_ja": "書籍"}),
    ("patents", {"ja": "産業財産権", "long_ja": "産業財産権"}),
    ("awards", {"ja": "受賞", "long_ja": "受賞"}),
])
PAPER_CATS = {"journal", "chapter", "intl_reviewed", "intl_other", "research_meeting"}
CJK = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")
MONTHS_EN = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec."]

T = {  # UI 文言
    "ja": {
        "kind_paper": "論文", "kind_talk": "発表", "kind_award": "受賞", "kind_event": "行事", "kind_other": "お知らせ",
        "all": "すべて", "invited": "招待", "fy": "年度", "fy_fmt": "{}年度", "search": "検索", "search_ph": "タイトル・著者・会議名",
        "project": "プロジェクト", "none_found": "該当する業績はありません。",
        "related_pubs": "関連業績", "related_grants": "関連する研究費", "back_research": "← 研究プロジェクト一覧",
        "role_pi": "代表", "role_co": "分担", "count_suffix": "件",
    },
}


# ------------------------------------------------------------------ helpers
def load_yaml(name):
    return yaml.safe_load((CONTENT / name).read_text(encoding="utf-8")) or {}


def load_rm(rid, cat):
    p = DATA / rid / f"{cat}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("items", [])


def L(d, lang, fallback=True):
    """{"ja":..,"en":..} から言語を選ぶ。"""
    if d is None or not isinstance(d, (dict, str, list)):
        return ""
    if isinstance(d, (str, list)):
        return _fix_folded(d)
    v = d.get(lang)
    if (v is None or v == "" or v == []) and fallback:
        v = d.get("ja") if lang == "en" else d.get("en")
    return _fix_folded(v) if v is not None else ""


_FOLD_RE = re.compile(r"(?<=[、。，．！？」』）])[ \t\n]+(?=[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef「『（])")


def _fix_folded(v):
    """YAML の折り返し（>-）で日本語の行末に入る余分な空白を取り除く。"""
    if isinstance(v, str):
        return _FOLD_RE.sub("", v)
    if isinstance(v, list):
        return [_fix_folded(x) for x in v]
    return v


def jp(text):
    """日本語を文節単位でしか改行しないようにする Jinja フィルタ。

    BudouX で文節に区切り、区切り位置に <wbr> を入れて word-break: keep-all の span で包む。
    文節の途中（例「助|教」「音響技|術」）では改行されず、空白・句読点・文節の切れ目でのみ改行される。
    文言を変えても自動で適用されるので、テンプレート側で | jp を付けておけばよい。
    """
    if text is None:
        return ""
    s = str(text)
    if not CJK.search(s) or _BUDOUX is None:
        return s
    chunks = _BUDOUX.parse(s)
    return Markup('<span class="kp">' + "<wbr>".join(html.escape(c, quote=False) for c in chunks) + "</span>")


def jpc(text):
    """見出し・リード文用。jp に加えて読点「、」の後を優先的な改行位置にする。

    読点で区切った節をそれぞれ inline-block にするので、1行に収まらないときは節の頭から次の行に送られる
    （例「〜解き明かし、日常の / 音コミュニケーション〜」ではなく「〜解き明かし、 / 日常の音〜」）。
    節が1行より長い場合は、その節の中で文節単位に折り返す。長い段落には使わない。
    """
    if text is None:
        return ""
    s = str(text)
    if not CJK.search(s) or _BUDOUX is None:
        return s
    clauses = [c for c in re.split(r"(?<=[、，,。！？])", s) if c]
    out = []
    for c in clauses:
        inner = "<wbr>".join(html.escape(x, quote=False) for x in _BUDOUX.parse(c))
        out.append(f'<span class="kc">{inner}</span>')
    return Markup('<span class="kp">' + "<wbr>".join(out) + "</span>")


_SKIP_TAGS = ("script", "style", "title", "textarea", "pre", "code")
_TAG_RE = re.compile(r"(<[^>]+>)")


def wrap_ja_html(doc):
    """出力HTML全体の日本語テキストに、文節の切れ目ごとに <wbr> を入れる。

    CSS 側で本文全体に word-break: keep-all を指定しているので、日本語は
    「文節の切れ目・空白・句読点」でだけ改行され、単語の途中（「助|教」など）では改行されない。
    テンプレートや YAML の文言を変えても、ビルドのたびに自動で適用される。
    """
    if _BUDOUX is None or "<body" not in doc:
        return doc
    head, body = doc.split("<body", 1)
    parts = _TAG_RE.split(body)
    skip = 0
    for k, part in enumerate(parts):
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", part)
            if m and m.group(2).lower() in _SKIP_TAGS:
                skip += -1 if m.group(1) else 1
            continue
        if skip or not CJK.search(part):
            continue
        text = html.unescape(part)
        parts[k] = "<wbr>".join(html.escape(c, quote=False) for c in _BUDOUX.parse(text))
    return head + "<body" + "".join(parts)


def esc(s):
    return html.escape(str(s or ""), quote=False)


def parse_date(s):
    if not s or str(s).startswith("9999"):
        return None
    parts = [int(x) for x in re.findall(r"\d+", str(s))[:3]]
    if not parts:
        return None
    y = parts[0]
    m = parts[1] if len(parts) > 1 else 1
    d = parts[2] if len(parts) > 2 else 1
    return dt.date(y, m, d), len(parts)


def fmt_date(s, lang, precision=None):
    p = parse_date(s)
    if not p:
        return ""
    d, n = p
    n = precision or n
    if lang == "en":
        return f"{MONTHS_EN[d.month-1]} {d.year}" if n >= 2 else str(d.year)
    return f"{d.year}年{d.month}月" if n >= 2 else f"{d.year}年"


def dot_date(s):
    p = parse_date(s)
    if not p:
        return ""
    d, n = p
    return [f"{d.year}", f"{d.year}.{d.month:02d}", f"{d.year}.{d.month:02d}.{d.day:02d}"][min(n, 3) - 1]


def fiscal_year(s):
    p = parse_date(s)
    if not p:
        return None
    d, _ = p
    return d.year if d.month >= 4 else d.year - 1


class Ctx:
    self_re: re.Pattern


def names(lst, lang, ctx, limit=None):
    if not lst:
        return ""
    arr = L(lst, lang) or []
    out = []
    for a in arr:
        n = (a.get("name") or "").strip()
        n = re.sub(r"^\s*([^,]+),\s*([^,]+)$", r"\1 \2", n) if CJK.search(n) else n
        e = esc(n)
        if ctx.self_re.search(n):
            e = f"<strong>{e}</strong>"
        out.append(e)
    if limit and len(out) > limit:
        out = out[:limit] + (["他"] if lang == "ja" else ["et al."])
    sep = "，" if lang == "ja" and any(CJK.search(a.get("name", "")) for a in arr) else ", "
    return sep.join(out)


def pages(it):
    a, b = it.get("starting_page"), it.get("ending_page")
    if a and b and a != b:
        return f"pp. {a}–{b}"
    if a:
        return f"p. {a}"
    return ""


def links_for(it, cat_key, rm_id, ctx):
    links = []
    ids = it.get("identifiers") or {}
    doi = (ids.get("doi") or [None])[0]
    if doi:
        links.append({"label": "DOI", "url": f"https://doi.org/{doi}"})
    for sa in it.get("see_also") or []:
        if not doi and sa.get("label") in ("url", "url2"):
            links.append({"label": "URL", "url": sa["@id"]})
            break
    for x in ctx.overrides.get("extra_links", {}).get(rm_id, []) or []:
        links.append(x)
    links.append({"label": "researchmap", "url": f"https://researchmap.jp/{ctx.rid_of[rm_id]}/{cat_key}/{rm_id}"})
    return links


# ------------------------------------------------------------ normalization
def classify(cat_key, it):
    if cat_key == "published_papers":
        t = it.get("published_paper_type")
        if t == "scientific_journal":
            return "journal"
        if t == "in_book":
            return "chapter"
        if t in ("international_conference_proceedings", None):
            return "intl_reviewed" if it.get("referee") else "intl_other"
        if t in ("research_society", "symposium"):
            return "research_meeting"
        return "intl_other"
    if cat_key == "misc":
        t = it.get("misc_type")
        if t in ("summary_international_conference",):
            return "intl_other"
        if t in ("technical_report", "summary_national_conference", "research_society"):
            return "research_meeting"
        return None  # 解説記事など（現状は表示しない）
    if cat_key == "presentations":
        return "domestic"
    if cat_key == "books_etc":
        return "books"
    if cat_key == "industrial_property_rights":
        return "patents"
    if cat_key == "awards":
        return "awards"
    return None


def cite(item, lang, ctx):
    """1件分の書誌を HTML で返す。"""
    it, c = item["raw"], item["cat"]
    title = L(it.get("paper_title") or it.get("presentation_title") or it.get("book_title")
              or it.get("industrial_property_right_title") or it.get("award_name"), lang)
    if it.get("invited"):  # タイトル先頭の「（招待講演）」は [招待] 表示と重複するので外す
        title = re.sub(r"^\s*[（(]\s*(招待講演|招待|invited( talk)?)\s*[）)]\s*", "", title or "", flags=re.I)
    jp = bool(CJK.search(title or ""))
    q1, q2, sep = ("“", "”", "，") if jp else ("“", "”", ", ")
    date = fmt_date(item["date"], "ja" if jp else "en")
    parts = []
    if c in PAPER_CATS:
        venue = L(it.get("publication_name"), lang)
        vol = it.get("volume")
        no = it.get("number")
        parts = [names(it.get("authors"), lang, ctx), f"{q1}{esc(title)}{q2}", f"<em>{esc(venue)}</em>" if venue else ""]
        if vol:
            parts.append(f"Vol. {esc(vol)}")
        if no:
            parts.append(f"No. {esc(no)}")
        parts += [pages(it), date]
    elif c == "domestic":
        ev = L(it.get("event"), lang)
        parts = [names(it.get("presenters"), lang, ctx), f"{q1}{esc(title)}{q2}", f"<em>{esc(ev)}</em>", date]
        if it.get("invited"):
            parts.insert(0, f"<span class=\"inv\">[{T[lang]['invited']}]</span>")
    elif c == "books":
        parts = [names(it.get("authors"), lang, ctx), f"<em>{esc(title)}</em>"]
        if it.get("book_owner_range"):
            parts.append(("担当：" if jp else "Part: ") + esc(L(it.get("book_owner_range"), lang)))
        parts += [esc(L(it.get("publisher"), lang)), date]
    elif c == "patents":
        parts = [names(it.get("inventors"), lang, ctx), esc(it.get("application_number")), f"{q1}{esc(title)}{q2}",
                 fmt_date(it.get("application_date"), "ja" if jp else "en")]
    elif c == "awards":
        award = esc(title)
        assoc = esc(L(it.get("association"), lang))
        target = L(it.get("award_title"), lang)
        parts = [f"<strong class=\"award\">{award}</strong>", assoc, date]
        if target:
            parts.append(f"{q1}{esc(target)}{q2}")
        win = names(it.get("winners"), lang, ctx)
        if win:
            parts.append(win)
    parts = [p for p in parts if p]
    if jp:  # 和文は斜体にしない
        parts = [p.replace("<em>", "").replace("</em>", "") for p in parts]
    end = "．" if jp else "."
    return Markup(sep.join(parts) + end)


# ------------------------------------------------------------------ members
def name_rx(name):
    """「小澤 賢司」→ 空白や区切りの有無を問わずにマッチする正規表現。"""
    parts = [re.escape(p) for p in re.split(r"[\s　]+", name.strip()) if p]
    return r"[\s　,]*".join(parts)


class Member:
    def __init__(self, d, kind):
        self.name = d["name"]
        self.kind = kind  # faculty / student / alumni
        self.title = d.get("title", "")
        self.raw = d
        pats = [name_rx(self.name)] + list(d.get("aliases") or [])
        if kind != "faculty" and not CJK.search(self.name):  # 英字名は姓名の順序違いも許す
            parts = self.name.split()
            if len(parts) == 2:
                pats.append(name_rx(f"{parts[1]} {parts[0]}"))
        self.rx = re.compile("|".join(f"(?:{p})" for p in pats), re.I)
        self.surname = re.split(r"[\s　]+", self.name.strip())[0]
        self.label = ""  # 文中での呼び方（後で決める）


def load_members():
    m = load_yaml("members.yaml")
    out = [Member(f, "faculty") for f in m.get("faculty") or []]
    for g in m.get("students") or []:
        out += [Member(s, "student") for s in g.get("members") or []]
    out += [Member(a, "alumni") for a in m.get("alumni") or []]
    surnames = {}
    for x in out:
        surnames[x.surname] = surnames.get(x.surname, 0) + 1
    for x in out:
        if x.kind == "faculty":
            x.label = f"{x.surname}{x.title}"
        elif surnames[x.surname] > 1:  # 同じ姓が複数いるときはフルネーム
            x.label = re.sub(r"[\s　]+", "", x.name) + "さん"
        else:
            x.label = f"{x.surname}さん"
    return m, out


def who(people, members):
    """著者・発表者リストから研究室メンバーを順に取り出す（教員→学生の順）。"""
    found = []
    arr = L(people, "ja") if isinstance(people, dict) else (people or [])
    for p in arr or []:
        n = (p.get("name") or "").strip()
        for mem in members:
            if mem.rx.search(n) and mem not in found:
                found.append(mem)
                break
    return sorted(found, key=lambda m: members.index(m))


def join_ja(labels):
    return "、".join(labels)


# ------------------------------------------------------------------ items
def norm_title(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


def build_items(ctx):
    items, seen = [], {}
    ov = ctx.overrides
    hide = set(map(str, ov.get("hide") or []))
    for rid in ctx.site["researchmap_ids"]:
        for cat_key in ["published_papers", "misc", "presentations", "books_etc", "industrial_property_rights", "awards"]:
            for it in load_rm(rid, cat_key):
                rm_id = str(it.get("rm:id"))
                if rm_id in hide:
                    continue
                c = str((ov.get("category") or {}).get(rm_id) or classify(cat_key, it) or "")
                if not c:
                    continue
                date = it.get("publication_date") or it.get("award_date") or it.get("application_date") or it.get("from_event_date") or ""
                tdict = (it.get("paper_title") or it.get("presentation_title") or it.get("book_title")
                         or it.get("industrial_property_right_title") or it.get("award_name") or {})
                title_any = " ".join(str(v) for v in tdict.values())
                venue_any = " ".join(str(v) for v in (it.get("publication_name") or it.get("event") or it.get("association") or {}).values())
                # 教員2人が共著の業績は両方の researchmap にあるので1件にまとめる
                doi = ((it.get("identifiers") or {}).get("doi") or [None])[0]
                key = ("doi", doi.lower()) if doi else ("t", c, norm_title(title_any), date[:7])
                if key in seen:
                    seen[key]["owners"].append(rid)
                    continue
                ctx.rid_of[rm_id] = rid
                item = {"id": rm_id, "rm_cat": cat_key, "cat": c, "raw": it, "date": date, "fy": fiscal_year(date),
                        "sort": (parse_date(date) or (dt.date(1900, 1, 1), 0))[0], "title_any": title_any,
                        "venue_any": venue_any, "projects": [], "owners": [rid]}
                item["links"] = links_for(it, cat_key, rm_id, ctx)
                seen[key] = item
                items.append(item)
    items.sort(key=lambda x: x["sort"], reverse=True)
    return items


def all_grants(ctx):
    """2人分の研究課題をまとめる（同じ課題番号・同じ題目は1件に）。"""
    out, seen = [], {}
    fac = {f["researchmap"].rstrip("/").split("/")[-1]: f for f in ctx.members_yaml.get("faculty") or []}
    for rid in ctx.site["researchmap_ids"]:
        f = fac.get(rid, {})
        surname = re.split(r"[\s　]+", f.get("name", rid))[0]
        for g in load_rm(rid, "research_projects"):
            num = ((g.get("identifiers") or {}).get("grant_number") or [None])[0]
            key = num or norm_title(L(g.get("research_project_title"), "ja"))
            role = g.get("research_project_owner_role")
            inv = [x.get("name", "") for x in (L(g.get("investigators"), "ja") or [])]
            if not role and inv:
                role = "principal_investigator" if re.search(name_rx(f.get("name", "")), inv[0]) else "coinvestigator"
            pi = surname if role == "principal_investigator" else None
            if key in seen:
                if pi and not seen[key]["pi"]:
                    seen[key]["pi"] = pi
                seen[key]["ids"].append(str(g["rm:id"]))
                continue
            kaken = next((sa["@id"] for sa in g.get("see_also") or [] if sa.get("label") == "kaken"), None)
            e = {"id": str(g["rm:id"]), "ids": [str(g["rm:id"])], "raw": g, "pi": pi,
                 "from": dot_date(g.get("from_date")), "to": dot_date(g.get("to_date")),
                 "sort": (parse_date(g.get("from_date")) or (dt.date(1900, 1, 1), 0))[0],
                 "active": (parse_date(g.get("to_date")) or (dt.date(2999, 1, 1), 0))[0] >= dt.date.today(),
                 "kaken": kaken}
            seen[key] = e
            out.append(e)
    out.sort(key=lambda x: (not x["active"], -x["sort"].toordinal()))
    return out


def link_projects(items, projects, grants, ctx):
    by_id = {i["id"]: i for i in items}
    grant_ids = {}
    for g in grants:
        for gid in g["ids"]:
            grant_ids[gid] = g
    for p in projects:
        ids = set()
        p_grants = set()
        for gid in p.get("grants") or []:
            g = grant_ids.get(str(gid))
            if g:
                p_grants.update(g["ids"])
        for i in items:  # 研究課題に紐づけられた業績
            rp = (i["raw"].get("identifiers") or {}).get("rm:research_project_id") or []
            if p_grants & set(map(str, rp)):
                ids.add(i["id"])
        if p.get("match"):
            rx = re.compile(p["match"], re.I)
            for i in items:
                if i["cat"] in ("awards", "books"):
                    continue
                if rx.search(i["title_any"]):
                    ids.add(i["id"])
        for k, v in (ctx.overrides.get("project_add") or {}).items():
            if v == p["slug"]:
                ids.add(str(k))
        for k, v in (ctx.overrides.get("project_remove") or {}).items():
            if v == p["slug"]:
                ids.discard(str(k))
        for i in ids:
            if i in by_id and p["slug"] not in by_id[i]["projects"]:
                by_id[i]["projects"].append(p["slug"])
        seen, pg = set(), []
        for gid in p.get("grants") or []:
            g = grant_ids.get(str(gid))
            if g and id(g) not in seen:
                seen.add(id(g))
                pg.append(g)
        p["_grants"] = pg


# ------------------------------------------------------------------ topics
_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def md_inline(s):
    """topics.yaml の本文：HTML をエスケープし、[文字](URL) をリンクにする。"""
    s = _fix_folded(str(s or "")).strip()
    out, pos = [], 0
    for m in _MD_LINK.finditer(s):
        out.append(esc(s[pos:m.start()]))
        out.append(f'<a href="{html.escape(m.group(2))}" rel="noopener">{esc(m.group(1))}</a>')
        pos = m.end()
    out.append(esc(s[pos:]))
    return Markup("".join(out))


def auto_topics(items, ctx):
    since = parse_date(str(ctx.site.get("auto_topics_since") or "2000-01-01"))[0]
    hide = set(map(str, ctx.overrides.get("topics_hide") or []))
    today = dt.date.today()
    groups = OrderedDict()
    for i in items:
        if i["sort"] < since or i["id"] in hide or i["sort"] > today + dt.timedelta(days=60):
            continue
        if i["cat"] in ("patents", "books"):
            kind = "other"
        elif i["cat"] == "awards":
            kind = "award"
        elif i["cat"] in ("journal", "chapter"):
            kind = "paper"
        else:
            kind = "talk"
        key = ("talk", norm_title(i["venue_any"]), i["date"][:7]) if kind == "talk" else (kind, i["id"])
        groups.setdefault(key, []).append(i)
    out = []
    for key, grp in groups.items():
        i = grp[0]
        it = i["raw"]
        title = L(it.get("paper_title") or it.get("presentation_title") or it.get("book_title")
                  or it.get("industrial_property_right_title") or it.get("award_name"), "ja")
        venue = L(it.get("publication_name") or it.get("event") or it.get("association") or it.get("publisher"), "ja")
        url = next((l["url"] for l in i["links"] if l["label"] in ("DOI", "URL")), None)
        if key[0] == "talk":
            people = []
            for g in grp:
                for m in who(g["raw"].get("presenters") or g["raw"].get("authors"), ctx.members):
                    if m not in people:
                        people.append(m)
            people.sort(key=lambda m: ctx.members.index(m))
            venue = re.sub(r"^\s*(Proceedings of (the )?|Proc\. (of )?(the )?)", "", venue, flags=re.I)
            if people:
                text = f"{esc(venue)}にて{join_ja([m.label for m in people])}が発表を行いました。"
            else:
                text = f"{esc(venue)}にて{len(grp)}件の発表を行いました。"
            if len(grp) == 1:
                text = f"{esc(venue)}にて{join_ja([m.label for m in people]) or '当研究室'}が「{esc(title)}」を発表しました。"
            if len(grp) > 1:
                url = None
        elif key[0] == "paper":
            lead = _first_member(it.get("authors"), ctx.members)
            subj = f"{lead.label}らの論文" if lead else "論文"
            text = f"{subj}「{esc(title)}」が{esc(venue)}に掲載されました。"
        elif key[0] == "award":
            win = who(it.get("winners"), ctx.members)
            subj = join_ja([m.label for m in win]) or "当研究室"
            target = L(it.get("award_title"), "ja")
            text = f"{subj}が{esc(venue)}より「{esc(title)}」を受賞しました。" + (f"（対象：{esc(target)}）" if target else "")
        else:
            text = f"「{esc(title)}」" + ("を出版しました。" if i["cat"] == "books" else "を出願しました。")
        out.append({"date": i["date"], "kind": key[0], "sort": i["sort"], "url": url, "auto": True,
                    "html": Markup(text), "image": None})
    return out


def _first_member(people, members):
    arr = L(people, "ja") or []
    for p in arr:
        n = (p.get("name") or "").strip()
        for mem in members:
            if mem.rx.search(n):
                return mem
    return None


def manual_topics(ctx):
    out = []
    for n in load_yaml("topics.yaml") or []:
        p = parse_date(n.get("date"))
        if not p:
            continue
        out.append({"date": str(n["date"]), "kind": n.get("kind", "other"), "sort": p[0], "url": n.get("url"),
                    "image": n.get("image"), "auto": False, "html": md_inline(n.get("text"))})
    return out


def group_by_month(topics):
    groups = OrderedDict()
    for t in topics:
        d = t["sort"]
        groups.setdefault((d.year, d.month), []).append(t)
    return [{"year": y, "month": m, "label": f"{y}年{m}月", "items": v} for (y, m), v in groups.items()]


# ------------------------------------------------------------------- build
def main():
    ctx = Ctx()
    ctx.site = load_yaml("site.yaml")
    ctx.overrides = load_yaml("overrides.yaml")
    ctx.rid_of = {}
    ctx.members_yaml, ctx.members = load_members()
    ctx.self_re = re.compile("|".join(f"(?:{m.rx.pattern})" for m in ctx.members), re.I)
    projects = load_yaml("projects.yaml")
    lab = load_yaml("lab.yaml")
    items = build_items(ctx)
    grants = all_grants(ctx)
    link_projects(items, projects, grants, ctx)
    topics = sorted(auto_topics(items, ctx) + manual_topics(ctx), key=lambda n: n["sort"], reverse=True)
    proj_by_slug = {p["slug"]: p for p in projects}
    used = {gid for p in projects for g in p["_grants"] for gid in g["ids"]}
    other_grants = [g for g in grants if not set(g["ids"]) & used]

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(ROOT / "assets", OUT / "assets")
    (OUT / ".nojekyll").write_text("")

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["jp"] = jp
    env.filters["jpc"] = jpc
    env.globals.update(L=L, CATEGORIES=CATEGORIES, dot_date=dot_date, fmt_date=fmt_date)
    today = dt.date.today()
    lang = "ja"
    for i in items:
        i["cite_ja"] = cite(i, lang, ctx)
    fys = sorted({i["fy"] for i in items if i["fy"]}, reverse=True)
    counts = {c: sum(1 for i in items if i["cat"] == c) for c in CATEGORIES}

    def render(tpl, path, **kw):
        root = "../" * path.count("/")
        html_ = env.get_template(tpl).render(
            lang=lang, t=T[lang], site=ctx.site, root=root, lang_root=root, path=path, today=today,
            projects=projects, proj_by_slug=proj_by_slug, members=ctx.members_yaml, **kw)
        html_ = wrap_ja_html(html_)
        out = OUT / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_, encoding="utf-8")

    render("index.html", "index.html", topics=topics[: int(ctx.site.get("top_topics_count", 6))], lab=lab)
    render("topics.html", "topics.html", months=group_by_month(topics), years=sorted({t["sort"].year for t in topics}, reverse=True))
    render("research.html", "research/index.html", other_grants=other_grants)
    for p in projects:
        rel = [i for i in items if p["slug"] in i["projects"]]
        render("project.html", f"research/{p['slug']}.html", p=p, rel=rel, pgrants=p["_grants"],
               items_by_id={i["id"]: i for i in items})
    render("publications.html", "publications.html", items=items, fys=fys, counts=counts)
    render("members.html", "members.html")
    render("lab.html", "lab.html", lab=lab)
    # 旧URLからの転送（トピックス・メンバー・研究室紹介）
    for old, new in {"topic.html": "topics.html", "past_topic.html": "topics.html", "member.html": "members.html",
                     "introduction.html": "lab.html"}.items():
        (OUT / old).write_text(f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={new}">'
                               f'<link rel="canonical" href="{new}"><a href="{new}">{new}</a>', encoding="utf-8")
    print(f"built: {len(items)} items, {len(topics)} topics, {len(projects)} projects, {len(grants)} grants -> {OUT}")


if __name__ == "__main__":
    main()
