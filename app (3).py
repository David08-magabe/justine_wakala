"""Mfumo wa kufunga hesabu za wakala (Streamlit)."""
import hmac
import io
import json
import os
import sqlite3
import time
import urllib.parse
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import requests
import streamlit as st

JINA = "Justine Wakala"
MITANDAO = [("mpesa", "M-Pesa", "Vodacom", "#d9232e"), ("mixx", "Mixx by Yas", "Tigo", "#2456a6"),
            ("airtel", "Airtel Money", "Airtel", "#d9232e"), ("halo", "HaloPesa", "Halotel", "#f28c18")]
BENKI = []  # hakuna benki kwenye toleo hili
LIPA = MITANDAO  # kila mtandao una Lipa Namba
MAKAMPUNI = MITANDAO + BENKI  # kila kitu chenye float na kamisheni
NOTI = [10000, 5000, 2000, 1000, 500]
ORODHA = [("deni", "Unaowadai"), ("wadai", "Pesa za watu ulizoshika"), ("matumizi", "Matumizi ya leo")]
MIEZI = ("Januari Februari Machi Aprili Mei Juni Julai Agosti "
         "Septemba Oktoba Novemba Desemba").split()
SAA = datetime.now(timezone(timedelta(hours=3)))


LOCAL = os.environ.get("WAKALA_LOCAL") == "1"  # hali ya majaribio kwenye kompyuta, bila Supabase


def _sql(q, a=()):
    con = sqlite3.connect(Path(__file__).with_name("wakala_local.db"))
    with con:
        con.execute("CREATE TABLE IF NOT EXISTS kumbukumbu (id TEXT PRIMARY KEY, data TEXT)")
        rows = con.execute(q, a).fetchall()
    con.close()
    return rows


def siri(ufunguo):
    if LOCAL:
        return {"NENOSIRI_MMILIKI": "mmiliki", "NENOSIRI_MFANYAKAZI": "mfanyakazi"}[ufunguo]
    return st.secrets[ufunguo]


def _url():
    return st.secrets["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + st.secrets.get("SUPABASE_TABLE", "kumbukumbu")


def _headers():
    key = st.secrets["SUPABASE_KEY"]
    h = {"apikey": key}
    if key.startswith("eyJ"):  # funguo za zamani (JWT) zinahitaji Authorization pia
        h["Authorization"] = "Bearer " + key
    return h


@st.cache_data(ttl=30, show_spinner=False)
def soma(kid):
    if LOCAL:
        r = _sql("SELECT data FROM kumbukumbu WHERE id=?", (kid,))
        return json.loads(r[0][0]) if r else {}
    r = requests.get(_url(), headers=_headers(), params={"select": "data", "id": "eq." + kid}, timeout=15)
    r.raise_for_status()
    j = r.json()
    return j[0]["data"] if j else {}


def hifadhi(kid, d):
    if LOCAL:
        _sql("REPLACE INTO kumbukumbu VALUES (?,?)", (kid, json.dumps(d)))
        soma.clear()
        siku_zote.clear()
        mitaji.clear()
        return
    h = {**_headers(), "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"}
    requests.post(_url(), headers=h, json={"id": kid, "data": d}, timeout=15).raise_for_status()
    soma.clear()
    siku_zote.clear()
    mitaji.clear()


@st.cache_data(ttl=30, show_spinner=False)
def siku_zote():
    if LOCAL:
        return {k: json.loads(v) for k, v in _sql("SELECT id, data FROM kumbukumbu ORDER BY id") if len(k) == 10}
    out, n = {}, 0
    while True:
        r = requests.get(_url(), headers=_headers(), timeout=15,
                         params={"select": "id,data", "order": "id", "limit": 1000, "offset": n})
        r.raise_for_status()
        rows = r.json()
        out.update({x["id"]: x["data"] for x in rows if len(x["id"]) == 10})
        if len(rows) < 1000:
            return out
        n += 1000


def num(s):
    return int("".join(c for c in str(s) if c in "0123456789") or 0)


def tzs(n):
    return f"{n:,} TZS"


def hesabu(d):
    tills = sum(d.get(k, 0) for k, *_ in MAKAMPUNI)
    lipa = sum(d.get("lp_" + k, 0) for k, *_ in LIPA)
    cash = sum(n * d.get(f"n{n}", 0) for n in NOTI) + d.get("sarafu", 0)
    jumla = tills + lipa + cash + d["jumla_deni"] - d["jumla_wadai"]
    return dict(tills=tills, lipa=lipa, cash=cash, jumla=jumla)


@st.cache_data(ttl=30, show_spinner=False)
def mitaji():
    if LOCAL:
        return {k[6:]: json.loads(v).get("mtaji", 0)
                for k, v in _sql("SELECT id, data FROM kumbukumbu WHERE id LIKE 'mtaji-%'")}
    r = requests.get(_url(), headers=_headers(), params={"select": "id,data", "id": "like.mtaji-*"}, timeout=15)
    r.raise_for_status()
    return {x["id"][6:]: x["data"].get("mtaji", 0) for x in r.json()}


def mtaji_wa(m):  # mtaji wa mwezi; kama haujawekwa, unatumika wa mwezi uliopita
    mt = {k: v for k, v in mitaji().items() if k <= m}
    return mt[max(mt)] if mt else 0


def tofauti_ya(siku, d, zote):
    """Jumla halisi minus tunachotarajia: mtaji + makato yote ya mwezi - matumizi yote ya mwezi."""
    kabla = [v for k, v in zote.items() if k.startswith(siku[:7]) and k < siku]
    tarajio = (mtaji_wa(siku[:7]) + d["makato"] - d["jumla_matumizi"]
               + sum(v["makato"] - v["jumla_matumizi"] for v in kabla))
    return hesabu(d)["jumla"] - tarajio


PESA = (["sarafu"]
        + [k for k, *_ in MITANDAO] + [p + k for k, *_ in LIPA for p in ("lp_", "mk_")]
        + [k for k, *_ in BENKI])


def pakia():
    s = st.session_state
    siku = s.siku.isoformat()
    zote = siku_zote()
    d = zote.get(siku, {})
    awali = [k for k in zote if k < siku]
    p = zote[awali[-1]] if awali and not d else {}
    values = {k: d.get(k, 0) for k in PESA}
    for k, v in values.items():
        s[k] = f"{v:,}" if v else ""
    for n in NOTI:
        s[f"n{n}"] = d.get(f"n{n}", 0)
    s.maelezo = d.get("maelezo", "")
    s.toleo = s.get("toleo", 0) + 1
    for k, _ in ORODHA:  # madeni yanahamia siku inayofuata
        rows = d.get(k, p.get(k, []) if k != "matumizi" else [])
        s["msingi_" + k] = pd.DataFrame(rows, columns=["Jina", "Kiasi"]).astype({"Jina": "object", "Kiasi": "float"})


def panga(k):
    n = num(st.session_state[k])
    st.session_state[k] = f"{n:,}" if n else ""


def sehemu(label, k, rangi=None):
    a, b = st.columns([1.2, 1], vertical_alignment="center")
    if rangi:
        label = f"<span class='beji' style='background:{rangi}'>{label}</span>"
    a.markdown(label, unsafe_allow_html=True)
    b.text_input(k, key=k, on_change=panga, args=(k,), placeholder="0 TZS", label_visibility="collapsed")


def kijani(maandishi):
    st.markdown(f"<div class='jumla'>{maandishi}</div>", unsafe_allow_html=True)


def excel(mwezi):
    siku = {k: d for k, d in siku_zote().items() if k.startswith(mwezi)}
    muhtasari, maelezo = [], []
    for k, d in siku.items():
        h = hesabu(d)
        muhtasari.append({"Tarehe": k, "Mtaji": mtaji_wa(mwezi), "Tills": h["tills"], "Lipa Namba": h["lipa"],
                          "Cash": h["cash"], "Jumla": h["jumla"], "Makato": d["makato"],
                          "Matumizi": d["jumla_matumizi"], "Tofauti": tofauti_ya(k, d, siku),
                          "Maelezo": d["maelezo"].lstrip("=")})
        maelezo += [{"Tarehe": k, "Aina": jina, "Jina au maelezo": str(n).lstrip("="), "Kiasi": a}
                    for o, jina in ORODHA for n, a in d[o]]
    com = soma("com-" + mwezi)
    faili = io.BytesIO()
    with pd.ExcelWriter(faili, engine="openpyxl") as w:
        pd.DataFrame(muhtasari).to_excel(w, sheet_name="Siku", index=False)
        pd.DataFrame(maelezo).to_excel(w, sheet_name="Madeni na Matumizi", index=False)
        pd.DataFrame([{"Mtandao": n, "Kamisheni": com.get(k, 0)} for k, n, *_ in MAKAMPUNI]
                     ).to_excel(w, sheet_name="Kamisheni", index=False)
    return faili.getvalue()


st.set_page_config(page_title=JINA, page_icon="📱", layout="wide")
st.markdown("""<style>
.block-container{max-width:1080px;padding-top:1.2rem}
footer{visibility:hidden}
.kichwa{background:linear-gradient(135deg,#0f766e,#115e59);color:#fff;border-radius:14px;padding:16px 22px;margin-bottom:14px}
.kichwa .jina{font-size:1.7rem;font-weight:800}
.kichwa p{color:#ccfbf1;margin:2px 0 0}
.hatua{display:flex;align-items:center;gap:10px;margin:2px 0}
.hatua span{background:#0f766e;color:#fff;border-radius:50%;min-width:28px;height:28px;display:flex;align-items:center;justify-content:center;font-weight:700}
.hatua b{font-size:1.1rem}
.beji{color:#fff;padding:2px 9px;border-radius:7px;font-size:.78rem;font-weight:600}
.jumla{background:#ecfdf5;color:#065f46;border:1px solid #a7f3d0;border-radius:8px;padding:8px 12px;font-weight:700;margin-top:8px}
.hali{border-radius:14px;padding:16px 20px;margin:6px 0 10px;color:#1f2937}
.hali b{font-size:1.6rem;display:block}
.sawa{background:#ecfdf5;border:1px solid #6ee7b7}.pungufu{background:#fef2f2;border:1px solid #fca5a5}
.zidi{background:#fffbeb;border:1px solid #fcd34d}.kimya{background:#f1f5f9;border:1px solid #cbd5e1}
.kadi{border:1px solid #d6dedb;background:#fff;color:#1f2937;border-radius:12px;padding:10px 14px}
.kadi b{display:block;font-size:1.3rem}
input{text-align:right}
</style>""", unsafe_allow_html=True)


def hatua(n, jina, maelezo):
    st.markdown(f"<div class='hatua'><span>{n}</span><b>{jina}</b></div>", unsafe_allow_html=True)
    st.caption(maelezo)


s = st.session_state
if "jukumu" not in s:
    _, katikati, _ = st.columns([1, 1.4, 1])
    with katikati:
        st.markdown(f"<div class='kichwa' style='text-align:center'><div class='jina'>📱 {JINA}</div>"
                    "<p>Ingia kufunga hesabu</p></div>", unsafe_allow_html=True)
        if siri("NENOSIRI_MMILIKI") == siri("NENOSIRI_MFANYAKAZI"):
            st.error("Nenosiri za mmiliki na mfanyakazi zinafanana. Zibadilishe kwenye Secrets.")
            st.stop()
        with st.form("ingia"):
            neno = st.text_input("Nenosiri", type="password")
            if st.form_submit_button("Ingia", type="primary", use_container_width=True):
                for jukumu, ufunguo in (("mmiliki", "NENOSIRI_MMILIKI"), ("mfanyakazi", "NENOSIRI_MFANYAKAZI")):
                    if hmac.compare_digest(neno.encode(), siri(ufunguo).encode()):
                        s.jukumu = jukumu
                        st.rerun()
                time.sleep(1.5)
                st.error("Nenosiri si sahihi.")
    st.stop()
MMILIKI = s.jukumu == "mmiliki"
try:  # onyesha kosa la hifadhidata kwa maneno yanayoeleweka
    siku_zote()
    mitaji()
except requests.RequestException as e:
    hali_kosa = getattr(e.response, "status_code", None)
    st.error(f"Imeshindwa kuunganisha na hifadhidata (kosa: {hali_kosa or 'mtandao/anwani'}).")
    st.markdown({404: "Jedwali halipatikani. Angalia kama SQL ilifanyika kwenye project ile ile ya URL, na kama "
                      "`SUPABASE_TABLE` kwenye Secrets lina jina sawa kabisa na jedwali.",
                 401: "Funguo (`SUPABASE_KEY`) si sahihi. Tumia Secret key ya project ile ile.",
                 403: "Hakuna ruhusa kwenye jedwali. Endesha mistari ya `grant` kwenye SQL Editor."}.get(
        hali_kosa, "Angalia `SUPABASE_URL` kwenye Secrets, na kama project haijasitishwa (paused)."))
    st.stop()
if LOCAL:
    st.warning("HALI YA MAJARIBIO kwenye kompyuta. Nenosiri: mmiliki au mfanyakazi. Data iko kwenye faili wakala_local.db.")
if "siku" not in s:
    s.siku = SAA.date()
if "msingi_deni" not in s or "toleo" not in s:  # kikao kipya au cha zamani
    pakia()

st.markdown(f"<div class='kichwa'><div class='jina'>📱 {JINA}</div>"
            f"<p>Kufunga hesabu ya siku &middot; {SAA:%H:%M} EAT</p></div>", unsafe_allow_html=True)
st.button("Toka", on_click=lambda: s.pop("jukumu"))
if MMILIKI:
    leo, ripoti = st.tabs(["📝 Funga siku", "📊 Ripoti ya mwezi"])
else:
    leo, ripoti = st.container(), st.container()

with leo:
    k1, k2 = st.columns([1, 2], vertical_alignment="bottom")
    if MMILIKI:
        k1.date_input("Tarehe", key="siku", on_change=pakia)
    else:  # mfanyakazi anaweza kufungua leo na jana tu
        k1.date_input("Tarehe", key="siku", on_change=pakia,
                      min_value=SAA.date() - timedelta(days=1), max_value=SAA.date())
    mtaji = mtaji_wa(s.siku.isoformat()[:7])
    if mtaji:
        k2.markdown(f"<div class='kadi'>💰 Mtaji wa mwezi {MIEZI[s.siku.month - 1]}<b>{tzs(mtaji)}</b></div>",
                    unsafe_allow_html=True)
    else:
        k2.warning("Mtaji wa mwezi haujawekwa. Weka kwenye **Ripoti ya mwezi**.")
    juu = st.container()  # matokeo yanajazwa hapa baada ya kuhesabu

    with st.container(border=True):
        hatua(1, "Pesa kwenye laini za simu", "Andika salio la kila laini ya simu (float) kama linavyoonekana sasa.")
        a, _ = st.columns([1.3, 1], gap="large")
        with a:
            for k, jina, kampuni, rangi in MITANDAO:
                sehemu(f"{jina} <span class='beji' style='background:{rangi}'>{kampuni}</span>", k)
        kijani(f"Jumla ya laini: {tzs(sum(num(s[k]) for k, *_ in MAKAMPUNI))}")

    with st.container(border=True):
        hatua(2, "Lipa Namba", "Andika salio lililopo kwenye Lipa Namba, na makato uliyokata leo kwa kila mtandao.")
        _, h2, h3 = st.columns([1.2, 1, 1])
        h2.caption("Salio")
        h3.caption("Makato ya leo")
        for k, jina, _, rangi in LIPA:
            a, b, c = st.columns([1.2, 1, 1], vertical_alignment="center")
            a.markdown(f"<span class='beji' style='background:{rangi}'>{jina}</span>", unsafe_allow_html=True)
            for col, key in ((b, "lp_" + k), (c, "mk_" + k)):
                col.text_input(key, key=key, on_change=panga, args=(key,), placeholder="0",
                               label_visibility="collapsed")
        kijani(f"Salio: {tzs(sum(num(s['lp_' + k]) for k, *_ in LIPA))} &nbsp;|&nbsp; "
               f"Makato: {tzs(sum(num(s['mk_' + k]) for k, *_ in LIPA))}")

    with st.container(border=True):
        hatua(3, "Cash mkononi", "Andika idadi ya noti za kila aina. Mfumo unajumlisha wenyewe.")
        _, h2, h3 = st.columns([1, 1.1, 1])
        h2.caption("Idadi")
        h3.caption("Jumla")
        for n in NOTI:
            a, b, c = st.columns([1, 1.1, 1], vertical_alignment="center")
            a.write(f"Noti {n:,}")
            b.number_input(f"n{n}", min_value=0, step=1, key=f"n{n}", label_visibility="collapsed")
            c.write(f"{n * s[f'n{n}']:,}")
        sehemu("Sarafu / chenji", "sarafu")
        kijani(f"Jumla ya cash: {tzs(sum(n * s[f'n{n}'] for n in NOTI) + num(s.sarafu))}")

    orodha = {}
    with st.container(border=True):
        hatua(4, "Madeni, pesa za watu na matumizi",
              "Bonyeza mstari wa chini wa jedwali ili kuongeza. Madeni na pesa za watu zinahamia siku inayofuata.")
        maelezo_ya = {"deni": "Watu wanaokudai", "wadai": "Pesa za watu ulizoshika", "matumizi": "Pesa ulizotumia leo"}
        for col, (k, jina) in zip(st.columns(3, gap="large"), ORODHA):
            with col:
                st.markdown(f"**{jina}**")
                st.caption(maelezo_ya[k])
                df = st.data_editor(
                    s["msingi_" + k], key=f"{k}_{s.toleo}", num_rows="dynamic", hide_index=True,
                    column_config={"Kiasi": st.column_config.NumberColumn(min_value=0, step=1, format="%d")})
                rows = [[str(n) if pd.notna(n) else "", int(a) if pd.notna(a) else 0]
                        for n, a in zip(df["Jina"], df["Kiasi"])]
                orodha[k] = [r for r in rows if r[0] not in ("", "nan", "None") or r[1]]
                kijani(f"Jumla: {tzs(sum(r[1] for r in orodha[k]))}")
    st.text_input("Maelezo ya siku (hiari)", key="maelezo", placeholder="Mfano: sababu ya upungufu au jambo la kukumbuka")

    d = {k: num(s[k]) for k in PESA}
    d["makato"] = sum(d["mk_" + k] for k, *_ in LIPA)
    d.update({f"n{n}": s[f"n{n}"] for n in NOTI}, maelezo=s.maelezo, **orodha)
    d.update({"jumla_" + k: sum(r[1] for r in orodha[k]) for k, _ in ORODHA})
    h = hesabu(d)
    x = tofauti_ya(s.siku.isoformat(), d, siku_zote())
    tarajio = h["jumla"] - x
    if not mtaji:
        hali, cls, kichwa, maelezo = "Weka mtaji", "kimya", "Mtaji haujawekwa", "Mmiliki aweke mtaji wa mwezi kwenye Ripoti ya mwezi."
    elif x == 0:
        hali, cls, kichwa, maelezo = "✅ Sawa kabisa", "sawa", "✅ Hesabu iko sawa", "Pesa ulizonazo zinalingana na unachotarajia."
    elif x < 0:
        hali, cls, kichwa = "❌ Upungufu", "pungufu", f"❌ Upungufu wa {tzs(-x)}"
        maelezo = "Una pesa pungufu. Angalia kama umesahau kuandika matumizi, au kuna salio lililoandikwa vibaya."
    else:
        hali, cls, kichwa = "⚠️ Ziada", "zidi", f"⚠️ Ziada ya {tzs(x)}"
        maelezo = "Una pesa zaidi. Angalia kama umesahau kuandika makato, au deni limelipwa."
    with juu:
        st.markdown(f"<div class='hali {cls}'><b>{kichwa}</b>{maelezo}</div>", unsafe_allow_html=True)
        m1, m2, m3 = st.columns(3)
        m1.metric("Pesa ulizonazo", tzs(h["jumla"]))
        m2.metric("Unachotarajia", tzs(tarajio) if mtaji else "—")
        m3.metric("Tofauti", tzs(x) if mtaji else "—")

    with st.expander("Angalia jinsi hesabu ilivyopatikana"):
        st.markdown(
            f"| Kipengele | Kiasi |\n|---|---:|\n| Cash | {tzs(h['cash'])} |\n"
            f"| Laini na benki | {tzs(h['tills'])} |\n| Lipa Namba | {tzs(h['lipa'])} |\n"
            f"| Unaowadai (+) | {tzs(d['jumla_deni'])} |\n| Pesa za watu ulizoshika (−) | {tzs(d['jumla_wadai'])} |\n"
            f"| **Pesa ulizonazo** | **{tzs(h['jumla'])}** |\n| Mtaji wa mwezi | {tzs(mtaji)} |\n"
            f"| Makato − matumizi ya mwezi hadi leo | {tzs(tarajio - mtaji)} |\n"
            f"| **Unachotarajia** | **{tzs(tarajio)}** |\n| **Tofauti** | **{tzs(x)}** |")

    a, b, c = st.columns([3, 1, 1])
    if a.button("💾 Hifadhi hesabu ya siku", type="primary", use_container_width=True):
        if mtaji:
            try:
                hifadhi(s.siku.isoformat(), d)
                st.success("Hesabu imehifadhiwa.")
            except requests.RequestException:
                st.error("Haikuhifadhiwa. Angalia internet kisha bonyeza tena.")
        else:
            st.warning("Weka mtaji kwanza.")
    if MMILIKI:
        b.download_button("⬇️ Excel ya mwezi", excel(s.siku.isoformat()[:7]), f"hesabu-{s.siku:%Y-%m}.xlsx",
                          use_container_width=True)
    ujumbe = (f"Hesabu {s.siku}\nMtaji: {tzs(mtaji)}\nJumla: {tzs(h['jumla'])}\n"
              f"Tofauti: {tzs(x)} ({hali})")
    c.link_button("💬 WhatsApp", "https://wa.me/?text=" + urllib.parse.quote(ujumbe), use_container_width=True)

with ripoti:
    if not MMILIKI:
        st.stop()
    st.button("🔄 Onesha upya", on_click=lambda: (siku_zote.clear(), mitaji.clear(), soma.clear()))
    zote = siku_zote()
    miezi = sorted({k[:7] for k in zote} | {s.siku.isoformat()[:7]}, reverse=True)
    mwezi = st.selectbox("Mwezi", miezi)
    com = soma("com-" + mwezi)
    with st.form("mtaji_" + mwezi):
        mt = st.number_input(f"Mtaji wa mwezi {mwezi} (TZS)", min_value=0, step=10000, value=mtaji_wa(mwezi))
        if st.form_submit_button("Hifadhi mtaji"):
            try:
                hifadhi("mtaji-" + mwezi, {"mtaji": int(mt)})
                st.toast("Mtaji umehifadhiwa ✅")
                st.rerun()
            except requests.RequestException:
                st.error("Haikuhifadhiwa. Angalia internet.")
    with st.form("kamisheni_" + mwezi):
        st.markdown("**Kamisheni za mwezi**")
        mpya = {k: col.number_input(jina, min_value=0, step=1000, value=com.get(k, 0), key=f"c{k}{mwezi}")
                for col, (k, jina, *_) in zip(st.columns(4), MAKAMPUNI)}
        if st.form_submit_button("Hifadhi kamisheni"):
            try:
                hifadhi("com-" + mwezi, mpya)
                com = mpya
            except requests.RequestException:
                st.error("Haikuhifadhiwa. Angalia internet.")
    siku = {k: v for k, v in zote.items() if k.startswith(mwezi)}
    makato = sum(v["makato"] for v in siku.values())
    matumizi = sum(v["jumla_matumizi"] for v in siku.values())
    for col, jina, v in zip(st.columns(4), ["Kamisheni", "Makato", "Matumizi", "Faida"],
                            [sum(com.values()), makato, matumizi, sum(com.values()) + makato - matumizi]):
        col.metric(jina, tzs(v))
    if siku:
        tof = {k[8:]: tofauti_ya(k, v, siku) for k, v in siku.items()}
        st.markdown(f"**Ziada / upungufu kwa siku** (siku zenye upungufu: {sum(t < 0 for t in tof.values())})")
        st.bar_chart(pd.Series(tof))
        st.markdown("**Makato kwa siku**")
        st.bar_chart(pd.Series({k[8:]: v["makato"] for k, v in siku.items()}))
    else:
        st.write("Bado hujafunga siku yoyote mwezi huu.")

    st.subheader("📈 Uchambuzi")
    faida_m = {m: sum(soma("com-" + m).values())
               + sum(v["makato"] - v["jumla_matumizi"] for k, v in zote.items() if k.startswith(m))
               for m in sorted({k[:7] for k in zote})[-6:]}
    if faida_m:
        st.markdown("**Faida ya miezi 6 ya karibuni**")
        st.bar_chart(pd.Series(faida_m))
    st.markdown("**Kamisheni kwa mtandao (mwezi huu)**")
    st.bar_chart(pd.Series({n: com.get(k, 0) for k, n, *_ in MAKAMPUNI}))
    st.markdown("**Makato ya Lipa Namba kwa mtandao (mwezi huu)**")
    st.bar_chart(pd.Series({n: sum(v.get("mk_" + k, 0) for v in siku.values()) for k, n, *_ in LIPA}))
    upungufu = [{"Tarehe": k, "Upungufu": tofauti_ya(k, v, siku), "Maelezo": v.get("maelezo", "")}
                for k, v in siku.items() if tofauti_ya(k, v, siku) < 0]
    st.markdown("**Siku zenye upungufu**")
    st.dataframe(pd.DataFrame(upungufu), hide_index=True) if upungufu else st.write("Hakuna.")
    st.markdown("**Matumizi ya mwezi**")
    mtm = [{"Tarehe": k, "Maelezo": n, "Kiasi": a} for k, v in siku.items() for n, a in v["matumizi"]]
    st.dataframe(pd.DataFrame(mtm), hide_index=True) if mtm else st.write("Hakuna.")
    if zote:
        mwisho = zote[max(zote)]
        for o, jina in ORODHA[:2]:
            st.markdown(f"**{jina} (hadi {max(zote)})**")
            st.dataframe(pd.DataFrame(mwisho[o], columns=["Jina", "Kiasi"]), hide_index=True) \
                if mwisho[o] else st.write("Hakuna.")
