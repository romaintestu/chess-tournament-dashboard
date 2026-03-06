#!/usr/bin/env python3
"""
Générateur de dashboard de tournoi d'échecs - echecs.asso.fr
Génère un fichier HTML autonome avec les données du tournoi.

Usage: python chess_dashboard.py [tournament_path] [max_rounds]
"""
import requests
from bs4 import BeautifulSoup
import json, re, sys
from pathlib import Path

BASE_URL = "https://www.echecs.asso.fr/Resultats.aspx"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9",
})

# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch_page(action: str, tournament_path: str = ""):
    url = f"{BASE_URL}?URL={tournament_path}&Action={action}"
    print(f"  GET {url}", file=sys.stderr)
    try:
        r = SESSION.get(url, timeout=15)
        r.raise_for_status()
        if 'charset' not in r.headers.get('content-type', '').lower():
            r.encoding = r.apparent_encoding or 'windows-1252'
        return BeautifulSoup(r.text, 'html.parser')
    except Exception as e:
        print(f"  ! {e}", file=sys.stderr)
        return None

# ---------------------------------------------------------------------------
# Table detection
# ---------------------------------------------------------------------------

def find_table(soup, kind: str):
    keywords = {'ech', 'ech.', 'blancs', 'noirs'} if kind == 'round' else {'pl', 'nom', 'elo', 'pts'}
    for t in soup.find_all('table'):
        ths = {th.get_text(strip=True).lower().rstrip('.') for th in t.find_all('th')}
        if ths & keywords:
            return t
    tables = soup.find_all('table')
    return max(tables, key=lambda t: len(t.find_all('tr'))) if tables else None

# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_name_elo(text: str):
    """'LASTNAME Firstname 1234 F' → (name, elo_str)"""
    text = text.strip()
    m = re.match(r'^(.+?)\s+(\d{3,4})\s*[A-Za-z]?\s*$', text)
    if m:
        return m.group(1).strip(), m.group(2)
    return text, None


def parse_elo(raw: str):
    """Extract numeric ELO from '1894 F' or '1894\xa0F'."""
    m = re.match(r'(\d{3,4})', raw.strip())
    return m.group(1) if m else None


def result_for_side(raw: str, side: str) -> str:
    r = raw.strip().replace(' ', '')
    if r == '1-0':   return '1' if side == 'w' else '0'
    if r == '0-1':   return '0' if side == 'w' else '1'
    if r in ('½-½', 'X-X', 'x-x', '0.5-0.5', '1/2-1/2'): return '½'
    if re.match(r'[01]-?F', r, re.I):
        val = '1' if r[0] == '1' else '0'
        return val if side == 'w' else ('1' if val == '0' else '0')
    if re.match(r'F-?[01]', r, re.I):
        val = '1' if r[-1] == '1' else '0'
        return ('F' if side == 'w' else val)
    if 'exempt' in r.lower(): return 'EX'
    return raw

# ---------------------------------------------------------------------------
# Round parsing
# ---------------------------------------------------------------------------

def parse_round(soup, round_num: int) -> list:
    """Parse a round page. Row structure with recursive=False (8 cols):
    Ech | Pts_white | Name_white | Elo_white | Result | Name_black | Elo_black | Pts_black
    """
    table = find_table(soup, 'round')
    if not table:
        return []
    matches = []
    for row in table.find_all('tr'):
        cells = row.find_all('td', recursive=False)
        texts = [c.get_text(strip=True) for c in cells]
        if len(texts) < 5:
            continue
        if not texts[0].isdigit():
            continue
        ech = texts[0]
        if len(texts) >= 8:
            # 8-col: Ech|Pts|Name|Elo|Res|Name|Elo|Pts
            white_pts  = texts[1]
            white_name = texts[2].strip()
            white_elo  = parse_elo(texts[3])
            result_raw = texts[4]
            black_name = texts[5].strip()
            black_elo  = parse_elo(texts[6])
            black_pts  = texts[7]
        elif len(texts) >= 6:
            # 6-col fallback: Ech|Pts|NameElo|Res|NameElo|Pts
            white_pts = texts[1]
            white_name, white_elo = parse_name_elo(texts[2])
            result_raw = texts[3]
            black_name, black_elo = parse_name_elo(texts[4])
            black_pts = texts[5]
        else:
            continue
        matches.append({
            'ech': ech,
            'white_pts': white_pts, 'white_name': white_name, 'white_elo': white_elo,
            'result': result_raw,
            'black_name': black_name, 'black_elo': black_elo, 'black_pts': black_pts,
        })
    return matches

# ---------------------------------------------------------------------------
# Classement parsing
# ---------------------------------------------------------------------------

def parse_classement(soup) -> list:
    table = find_table(soup, 'classement')
    if not table:
        return []
    header_map = {}
    players = []
    for row in table.find_all('tr'):
        # recursive=False: only direct child tds
        cells = row.find_all('td', recursive=False)
        if not cells:
            continue
        texts = [c.get_text(strip=True) for c in cells]
        if not texts[0].isdigit():
            # Detect header row (uses td, not th, on this site)
            if not header_map and any(t.lower().rstrip('.') in ('pl', 'nom', 'elo') for t in texts):
                header_map = {t.lower().rstrip('.'): i for i, t in enumerate(texts)}
            continue
        def g(key, fb=''):
            i = header_map.get(key, -1)
            return texts[i] if 0 <= i < len(texts) else fb
        players.append({
            'rank': texts[0],
            'name': g('nom', texts[1] if len(texts) > 1 else ''),
            'elo':  g('elo'),
            'cat':  g('cat'),
            'club': g('club'),
            'pts':  g('pts'),
            'perf': g('perf'),
        })
    return players

# ---------------------------------------------------------------------------
# Build player database
# ---------------------------------------------------------------------------

def norm(s: str) -> str:
    return re.sub(r'\s+', ' ', (s or '').strip().upper())


def build_data(rounds: dict, classement: list) -> list:
    # Index classement
    cl_idx = {norm(p['name']): p for p in classement}

    # Category rankings (order = classement order)
    cat_rank_map = {}
    cat_counts = {}
    for p in classement:
        cat = p.get('cat', '')
        if cat and cat not in ('', '-'):
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
            cat_rank_map[(norm(p['name']), cat)] = cat_counts[cat]

    # Seed players from classement
    players = {}
    for p in classement:
        n = norm(p['name'])
        cat = p.get('cat', '')
        players[n] = {
            'name': p['name'], 'elo': p.get('elo', ''),
            'rank': p.get('rank', ''), 'cat': cat,
            'cat_rank': cat_rank_map.get((n, cat)),
            'pts': p.get('pts', ''), 'club': p.get('club', ''),
            'rounds': [],
        }

    def fuzzy_key(n):
        for pk in players:
            if pk[:12] and pk[:12] == n[:12]:
                return pk
        return None

    def get_or_create(raw, elo=None):
        n = norm(raw)
        if n in players: return n
        k = fuzzy_key(n)
        if k: return k
        players[n] = {'name': raw, 'elo': elo or '', 'rank': None,
                      'cat': '', 'cat_rank': None, 'pts': '', 'club': '', 'rounds': []}
        return n

    for rnum in sorted(rounds.keys()):
        for match in rounds[rnum]:
            for side in ('w', 'b'):
                pname = match['white_name'] if side == 'w' else match['black_name']
                pelo  = match['white_elo']  if side == 'w' else match['black_elo']
                ppts  = match['white_pts']  if side == 'w' else match['black_pts']
                if not pname or pname == 'EXEMPT':
                    continue
                pk = get_or_create(pname, pelo)
                if any(r['round'] == rnum for r in players[pk]['rounds']):
                    continue

                opp_name = match['black_name'] if side == 'w' else match['white_name']
                opp_elo  = match['black_elo']  if side == 'w' else match['white_elo']
                opp_n    = norm(opp_name) if opp_name and opp_name != 'EXEMPT' else None
                opp_rank = None
                if opp_n:
                    ok = opp_n if opp_n in players else fuzzy_key(opp_n)
                    if ok: opp_rank = players[ok].get('rank')

                players[pk]['rounds'].append({
                    'round': rnum,
                    'ech': match['ech'],
                    'color': 'Blanc' if side == 'w' else 'Noir',
                    'opponent': opp_name,
                    'opponent_elo': opp_elo,
                    'opponent_rank': opp_rank,
                    'result': result_for_side(match['result'], side),
                    'pts': ppts,
                })

    out = list(players.values())
    for p in out:
        p['rounds'].sort(key=lambda r: r['round'])
    out.sort(key=lambda p: int(p['rank']) if str(p.get('rank') or '').isdigit() else 9999)
    return out

# ---------------------------------------------------------------------------
# HTML template
# ---------------------------------------------------------------------------

HTML = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Dashboard Tournoi d'Echecs</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',system-ui,sans-serif;background:#f0f2f5;color:#1a1a2e;min-height:100vh}
header{background:linear-gradient(135deg,#1a1a2e,#16213e);color:#fff;padding:18px 32px;display:flex;align-items:center;gap:16px}
header h1{font-size:1.35rem;font-weight:700;letter-spacing:-0.01em}
header p{font-size:0.82rem;opacity:.6;margin-top:2px}

.search-bar{background:#fff;padding:14px 32px;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:16px;position:sticky;top:0;z-index:100;box-shadow:0 2px 10px rgba(0,0,0,.07)}
.search-wrap{position:relative;flex:1;max-width:480px}
.search-wrap input{width:100%;padding:9px 14px 9px 38px;border:2px solid #e2e8f0;border-radius:8px;font-size:.95rem;outline:none;transition:border-color .2s}
.search-wrap input:focus{border-color:#4361ee}
.search-icon{position:absolute;left:11px;top:50%;transform:translateY(-50%);font-size:1rem;pointer-events:none}
.suggestions{position:absolute;top:calc(100% + 4px);left:0;right:0;background:#fff;border:1px solid #e2e8f0;border-radius:10px;box-shadow:0 8px 28px rgba(0,0,0,.13);max-height:300px;overflow-y:auto;z-index:200;display:none}
.suggestions.open{display:block}
.sug-item{padding:9px 16px;cursor:pointer;display:flex;align-items:center;gap:10px;border-bottom:1px solid #f8fafc}
.sug-item:last-child{border-bottom:none}
.sug-item:hover{background:#f8fafc}
.sug-rank{font-size:.75rem;color:#94a3b8;min-width:32px}
.sug-name{font-weight:500;flex:1}
.sug-elo{font-size:.8rem;color:#94a3b8}
.player-count{font-size:.82rem;color:#94a3b8}

main{padding:24px 32px;max-width:1200px;margin:0 auto}

.placeholder{text-align:center;padding:80px 20px;color:#94a3b8}
.placeholder .big{font-size:56px;margin-bottom:12px}
.placeholder p{font-size:1.05rem}

.player-hdr{margin-bottom:22px}
.player-name{font-size:1.75rem;font-weight:800;color:#1a1a2e;line-height:1.1}
.player-meta{font-size:.88rem;color:#64748b;margin-top:5px}

.stats-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin-bottom:22px}
.card{background:#fff;border-radius:12px;padding:18px 20px;box-shadow:0 2px 8px rgba(0,0,0,.06)}
.card .lbl{font-size:.72rem;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em;margin-bottom:6px}
.card .val{font-size:1.7rem;font-weight:800;color:#1a1a2e;line-height:1}
.card .sub{font-size:.75rem;color:#94a3b8;margin-top:5px}
.card.blue .val{color:#4361ee}
.card.green .val{color:#16a34a}

.section{background:#fff;border-radius:12px;padding:22px 24px;box-shadow:0 2px 8px rgba(0,0,0,.06);margin-bottom:22px}
.sec-title{font-size:.95rem;font-weight:700;color:#1a1a2e;margin-bottom:18px;display:flex;align-items:center;gap:8px}
.sec-dot{width:7px;height:7px;border-radius:50%;background:#4361ee;flex-shrink:0}

.chart-wrap{position:relative;height:210px}

table{width:100%;border-collapse:collapse}
th{text-align:left;padding:9px 12px;font-size:.76rem;color:#94a3b8;text-transform:uppercase;letter-spacing:.05em;border-bottom:2px solid #e2e8f0;font-weight:600;white-space:nowrap}
td{padding:11px 12px;font-size:.88rem;border-bottom:1px solid #f1f5f9;vertical-align:middle}
tr:last-child td{border-bottom:none}
tbody tr:hover td{background:#fafbff}

.rnd{font-weight:700;color:#4361ee}
.ech-pill{display:inline-block;padding:3px 11px;border-radius:20px;font-size:.8rem;font-weight:700;background:#eef2ff;color:#4361ee}
.col-blanc{display:inline-block;padding:2px 9px;border-radius:4px;font-size:.75rem;font-weight:600;background:#f8fafc;border:1px solid #e2e8f0;color:#475569}
.col-noir{display:inline-block;padding:2px 9px;border-radius:4px;font-size:.75rem;font-weight:600;background:#1e293b;color:#fff}

.res{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:50%;font-weight:700;font-size:.82rem}
.res-w{background:#dcfce7;color:#16a34a}
.res-d{background:#fef9c3;color:#ca8a04}
.res-l{background:#fee2e2;color:#dc2626}
.res-x{background:#f1f5f9;color:#64748b}

.opp-name{font-weight:500}
.opp-sub{font-size:.77rem;color:#94a3b8;margin-top:2px}

.kpi-row{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.kpi-chip{display:flex;flex-direction:column;align-items:center;padding:8px 12px;border-radius:8px;border:2px solid #e2e8f0;min-width:56px;gap:2px}
.kpi-chip .kpi-r{font-size:.7rem;color:#94a3b8;font-weight:600}
.kpi-chip .kpi-e{font-size:1.1rem;font-weight:800}
.kpi-chip .kpi-dot{width:6px;height:6px;border-radius:50%;margin-top:2px}
.kpi-chip.kc-w{border-color:#bbf7d0;background:#f0fdf4}
.kpi-chip.kc-w .kpi-e{color:#16a34a}
.kpi-chip.kc-w .kpi-dot{background:#16a34a}
.kpi-chip.kc-d{border-color:#fef08a;background:#fefce8}
.kpi-chip.kc-d .kpi-e{color:#ca8a04}
.kpi-chip.kc-d .kpi-dot{background:#ca8a04}
.kpi-chip.kc-l{border-color:#fecaca;background:#fff5f5}
.kpi-chip.kc-l .kpi-e{color:#dc2626}
.kpi-chip.kc-l .kpi-dot{background:#dc2626}
.kpi-chip.kc-x{border-color:#e2e8f0;background:#f8fafc}
.kpi-chip.kc-x .kpi-e{color:#64748b}
.kpi-chip.kc-x .kpi-dot{background:#94a3b8}
.kpi-legend{font-size:.75rem;color:#94a3b8;margin-top:4px}

@media(max-width:640px){
  header{padding:14px 16px}
  .search-bar{padding:12px 16px}
  main{padding:16px}
  .player-name{font-size:1.35rem}
}
</style>
</head>
<body>
<header>
  <div>
    <h1>♟ Dashboard Tournoi d'Echecs</h1>
    <p>Suivi des performances individuelles par ronde</p>
  </div>
</header>

<div class="search-bar">
  <div class="search-wrap">
    <span class="search-icon">🔍</span>
    <input id="q" type="text" placeholder="Rechercher un joueur…" autocomplete="off" spellcheck="false">
    <div class="suggestions" id="sug"></div>
  </div>
  <span class="player-count" id="pcount"></span>
</div>

<main id="main">
  <div class="placeholder">
    <div class="big">♞</div>
    <p>Entrez le nom d'un joueur pour afficher son tableau de bord</p>
  </div>
</main>

<script>
const DATA = PLAYERS_JSON;

document.getElementById('pcount').textContent = DATA.length + ' joueurs';

const qEl  = document.getElementById('q');
const sugEl = document.getElementById('sug');
const mainEl = document.getElementById('main');
let chart = null;

qEl.addEventListener('input', () => {
  const q = qEl.value.trim().toUpperCase();
  if (!q) { sugEl.classList.remove('open'); return; }
  const hits = DATA.filter(p => p.name && p.name.toUpperCase().includes(q)).slice(0, 12);
  if (!hits.length) { sugEl.classList.remove('open'); return; }
  sugEl.innerHTML = hits.map(p =>
    `<div class="sug-item" data-idx="${DATA.indexOf(p)}">
      <span class="sug-rank">#${p.rank||'?'}</span>
      <span class="sug-name">${esc(p.name)}</span>
      <span class="sug-elo">${p.elo||''}</span>
    </div>`
  ).join('');
  sugEl.classList.add('open');
  sugEl.querySelectorAll('.sug-item').forEach(el => {
    el.addEventListener('click', () => {
      showPlayer(DATA[+el.dataset.idx]);
      qEl.value = DATA[+el.dataset.idx].name;
      sugEl.classList.remove('open');
    });
  });
});

document.addEventListener('click', e => {
  if (!e.target.closest('.search-wrap')) sugEl.classList.remove('open');
});

function esc(s){ return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }

function resClass(r){
  if(r==='1') return 'res-w';
  if(r==='0') return 'res-l';
  if(r==='½') return 'res-d';
  return 'res-x';
}
function kpiClass(r){
  if(r==='1') return 'kc-w';
  if(r==='0') return 'kc-l';
  if(r==='½') return 'kc-d';
  return 'kc-x';
}
function resColor(r){
  if(r==='1') return '#16a34a';
  if(r==='0') return '#dc2626';
  if(r==='½') return '#ca8a04';
  return '#94a3b8';
}

function calcScore(rounds){
  let w=0,d=0,l=0;
  rounds.forEach(r=>{
    if(r.result==='1')w++;
    else if(r.result==='½')d++;
    else if(r.result==='0')l++;
  });
  return `${w}V / ${d}N / ${l}D`;
}

function showPlayer(p) {
  const rounds = p.rounds || [];
  const echRounds = rounds.filter(r => r.ech && !isNaN(+r.ech));

  /* ---- KPI chips ---- */
  const kpiHtml = echRounds.length ? `
    <div class="kpi-row">
      ${echRounds.map(r => `
        <div class="kpi-chip ${kpiClass(r.result)}">
          <span class="kpi-r">R${r.round}</span>
          <span class="kpi-e">${r.ech}</span>
          <span class="kpi-dot"></span>
        </div>`).join('')}
    </div>
    <div class="kpi-legend">Echiquier par ronde · couleur = résultat (🟢 victoire · 🟡 nulle · 🔴 défaite)</div>
  ` : '<p style="color:#94a3b8;font-style:italic">Pas de données</p>';

  /* ---- rounds table ---- */
  const rowsHtml = rounds.map(r => `
    <tr>
      <td><span class="rnd">R${r.round}</span></td>
      <td><span class="ech-pill">${r.ech||'—'}</span></td>
      <td><span class="${r.color==='Blanc'?'col-blanc':'col-noir'}">${r.color}</span></td>
      <td>
        <div class="opp-name">${esc(r.opponent||'EXEMPT')}</div>
        ${r.opponent_elo?`<div class="opp-sub">ELO ${r.opponent_elo}</div>`:''}
      </td>
      <td>${r.opponent_rank?'#'+r.opponent_rank:'—'}</td>
      <td>${r.pts||'—'}</td>
      <td><span class="res ${resClass(r.result)}">${r.result}</span></td>
    </tr>`).join('');

  /* ---- category section ---- */
  const catHtml = p.cat ? `
    <div class="stats-row" style="margin-bottom:22px">
      <div class="card"><div class="lbl">Catégorie</div><div class="val" style="font-size:1.2rem">${esc(p.cat)}</div></div>
      <div class="card green"><div class="lbl">Rang Catégorie</div><div class="val">${p.cat_rank?'#'+p.cat_rank:'—'}</div><div class="sub">${esc(p.cat)}</div></div>
    </div>` : '';

  mainEl.innerHTML = `
    <div class="player-hdr">
      <div class="player-name">${esc(p.name)}</div>
      <div class="player-meta">ELO ${p.elo||'?'} · ${esc(p.club||'')} · ${rounds.length} ronde(s)</div>
    </div>

    <div class="stats-row">
      <div class="card blue"><div class="lbl">Classement Général</div><div class="val">${p.rank?'#'+p.rank:'—'}</div><div class="sub">sur ${DATA.length} joueurs</div></div>
      <div class="card"><div class="lbl">Points</div><div class="val">${p.pts||'—'}</div><div class="sub">score tournoi</div></div>
      ${p.cat?`<div class="card"><div class="lbl">Catégorie</div><div class="val" style="font-size:1.1rem">${esc(p.cat)}</div><div class="sub">Rang: ${p.cat_rank?'#'+p.cat_rank:'—'}</div></div>`:''}
      <div class="card"><div class="lbl">Bilan</div><div class="val" style="font-size:1rem;padding-top:6px">${calcScore(rounds)}</div><div class="sub">V / Nulles / D</div></div>
    </div>

    <div class="section">
      <div class="sec-title"><span class="sec-dot"></span>Evolution de l'Echiquier</div>
      ${kpiHtml}
      ${echRounds.length>1?`<div class="chart-wrap" style="margin-top:20px"><canvas id="echChart"></canvas></div>`:''}
    </div>

    <div class="section">
      <div class="sec-title"><span class="sec-dot"></span>Détail des Rondes</div>
      ${rounds.length ? `<table>
        <thead><tr>
          <th>Ronde</th><th>Ech.</th><th>Couleur</th><th>Adversaire</th><th>Cl. Adv.</th><th>Pts avant</th><th>Résultat</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>` : '<p style="color:#94a3b8;font-style:italic">Aucune ronde</p>'}
    </div>
  `;

  /* ---- Chart ---- */
  if (echRounds.length > 1) {
    if (chart) chart.destroy();
    chart = new Chart(document.getElementById('echChart').getContext('2d'), {
      type: 'line',
      data: {
        labels: echRounds.map(r=>'R'+r.round),
        datasets: [{
          data: echRounds.map(r=>+r.ech),
          borderColor: '#4361ee',
          backgroundColor: 'rgba(67,97,238,.07)',
          borderWidth: 2.5,
          tension: 0.35,
          fill: true,
          pointBackgroundColor: echRounds.map(r=>resColor(r.result)),
          pointBorderColor: echRounds.map(r=>resColor(r.result)),
          pointRadius: 9,
          pointHoverRadius: 11,
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: {
          y: {
            reverse: true,
            title: { display: true, text: 'N° Echiquier (1 = meilleur)' },
            ticks: { precision: 0, stepSize: 1 },
            grid: { color: '#f1f5f9' }
          },
          x: { grid: { display: false } }
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              title: items => {
                const r = echRounds[items[0].dataIndex];
                return `Ronde ${r.round} — Echiquier ${r.ech}`;
              },
              label: item => {
                const r = echRounds[item.dataIndex];
                const res = r.result==='1'?'Victoire':r.result==='0'?'Défaite':r.result==='½'?'Nulle':r.result;
                return [`vs ${r.opponent||'EXEMPT'}`, res];
              }
            }
          }
        }
      }
    });
  }
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# High-level API (usable as a module)
# ---------------------------------------------------------------------------

def load_tournament(tournament_path: str, max_rounds: int = 9) -> list:
    """Fetch and parse a full tournament. Returns list of player dicts."""
    cl_soup = fetch_page("Cl", tournament_path)
    classement = parse_classement(cl_soup) if cl_soup else []

    rounds = {}
    for r in range(1, max_rounds + 1):
        soup = fetch_page(f"{r:02d}", tournament_path)
        if not soup:
            continue
        matches = parse_round(soup, r)
        if not matches:
            break
        rounds[r] = matches

    return build_data(rounds, classement)


# ---------------------------------------------------------------------------
# Main (CLI usage)
# ---------------------------------------------------------------------------

def main():
    tournament_path = sys.argv[1] if len(sys.argv) > 1 else "Tournois/Id/70442/70442"
    max_rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 9

    print("=== Chess Dashboard Generator ===", file=sys.stderr)
    players = load_tournament(tournament_path, max_rounds)

    if not players:
        print("ERROR: no data fetched.", file=sys.stderr)
        sys.exit(1)

    data_json = json.dumps(players, ensure_ascii=False)
    html = HTML.replace('PLAYERS_JSON', data_json)

    out = Path("chess_dashboard.html")
    out.write_text(html, encoding='utf-8')
    print(f"\n✓ Saved: {out.absolute()}", file=sys.stderr)
    print(f"  Open: file://{out.absolute()}", file=sys.stderr)


if __name__ == '__main__':
    main()
