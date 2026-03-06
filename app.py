#!/usr/bin/env python3
"""
Serveur Flask – Dashboard de tournoi d'échecs
Usage: python app.py
Ouvrir: http://localhost:5000
"""
from flask import Flask, jsonify, request
import chess_dashboard as cd
import sys

app = Flask(__name__)

# Simple cache mémoire  { tournament_id: [players] }
_cache: dict[str, list] = {}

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

header{background:linear-gradient(135deg,#1a1a2e,#16213e);color:#fff;padding:20px 32px}
header h1{font-size:1.4rem;font-weight:700}
header p{font-size:.82rem;opacity:.6;margin-top:3px}

/* ---- Input panel ---- */
.input-panel{background:#fff;padding:20px 32px;border-bottom:1px solid #e2e8f0;display:flex;flex-wrap:wrap;align-items:flex-end;gap:16px;position:sticky;top:0;z-index:100;box-shadow:0 2px 10px rgba(0,0,0,.07)}
.field{display:flex;flex-direction:column;gap:5px}
.field label{font-size:.75rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:.05em}
.field input{padding:9px 14px;border:2px solid #e2e8f0;border-radius:8px;font-size:.92rem;outline:none;min-width:200px;transition:border-color .2s}
.field input:focus{border-color:#4361ee}
.field.player-field{position:relative;flex:1;min-width:220px}
.btn{padding:9px 22px;border-radius:8px;border:none;font-size:.9rem;font-weight:600;cursor:pointer;transition:all .2s;white-space:nowrap;align-self:flex-end}
.btn-primary{background:#4361ee;color:#fff}
.btn-primary:hover{background:#3451d1}
.btn-primary:disabled{background:#c7d2fe;cursor:default}

/* Suggestions */
.suggestions{position:absolute;top:calc(100% + 4px);left:0;right:0;background:#fff;border:1px solid #e2e8f0;border-radius:10px;box-shadow:0 8px 28px rgba(0,0,0,.13);max-height:280px;overflow-y:auto;z-index:200;display:none}
.suggestions.open{display:block}
.sug-item{padding:9px 16px;cursor:pointer;display:flex;align-items:center;gap:10px;border-bottom:1px solid #f8fafc}
.sug-item:last-child{border-bottom:none}
.sug-item:hover{background:#f8fafc}
.sug-rank{font-size:.75rem;color:#94a3b8;min-width:32px}
.sug-name{font-weight:500;flex:1}
.sug-elo{font-size:.8rem;color:#94a3b8}

.status{font-size:.82rem;color:#64748b;align-self:center}
.status.loading{color:#4361ee}
.status.error{color:#dc2626}

/* ---- Main content ---- */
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
.kpi-chip.kc-w{border-color:#bbf7d0;background:#f0fdf4}.kpi-chip.kc-w .kpi-e{color:#16a34a}.kpi-chip.kc-w .kpi-dot{background:#16a34a}
.kpi-chip.kc-d{border-color:#fef08a;background:#fefce8}.kpi-chip.kc-d .kpi-e{color:#ca8a04}.kpi-chip.kc-d .kpi-dot{background:#ca8a04}
.kpi-chip.kc-l{border-color:#fecaca;background:#fff5f5}.kpi-chip.kc-l .kpi-e{color:#dc2626}.kpi-chip.kc-l .kpi-dot{background:#dc2626}
.kpi-chip.kc-x{border-color:#e2e8f0;background:#f8fafc}.kpi-chip.kc-x .kpi-e{color:#64748b}.kpi-chip.kc-x .kpi-dot{background:#94a3b8}
.kpi-legend{font-size:.75rem;color:#94a3b8;margin-top:4px}

.spinner{display:inline-block;width:14px;height:14px;border:2px solid #c7d2fe;border-top-color:#4361ee;border-radius:50%;animation:spin .7s linear infinite;vertical-align:middle;margin-right:6px}
@keyframes spin{to{transform:rotate(360deg)}}

@media(max-width:640px){
  header,main,.input-panel{padding-left:16px;padding-right:16px}
  .player-name{font-size:1.35rem}
}
</style>
</head>
<body>

<header>
  <h1>♟ Dashboard Tournoi d'Echecs</h1>
  <p>Suivi des performances individuelles par ronde</p>
</header>

<div class="input-panel">
  <div class="field">
    <label>ID du tournoi</label>
    <input id="tid" type="text" placeholder="ex: 70442" value="" spellcheck="false">
  </div>
  <button class="btn btn-primary" id="loadBtn" onclick="loadTournament()">Charger</button>
  <div class="field player-field" id="playerFieldWrap" style="display:none">
    <label>Joueur</label>
    <input id="q" type="text" placeholder="Rechercher un joueur…" autocomplete="off" spellcheck="false">
    <div class="suggestions" id="sug"></div>
  </div>
  <span class="status" id="status"></span>
</div>

<main id="main">
  <div class="placeholder">
    <div class="big">♞</div>
    <p>Entrez un ID de tournoi et cliquez sur <strong>Charger</strong></p>
  </div>
</main>

<script>
let DATA = [];
let chart = null;

const tidEl   = document.getElementById('tid');
const loadBtn = document.getElementById('loadBtn');
const qEl     = document.getElementById('q');
const sugEl   = document.getElementById('sug');
const mainEl  = document.getElementById('main');
const statusEl= document.getElementById('status');
const playerFieldWrap = document.getElementById('playerFieldWrap');

// Allow pressing Enter in the ID field
tidEl.addEventListener('keydown', e => { if(e.key==='Enter') loadTournament(); });

async function loadTournament() {
  const tid = tidEl.value.trim();
  if (!tid) { setStatus('Entrez un ID de tournoi', 'error'); return; }

  loadBtn.disabled = true;
  playerFieldWrap.style.display = 'none';
  qEl.value = '';
  mainEl.innerHTML = '<div class="placeholder"><div class="big" style="font-size:36px">⏳</div><p>Chargement des données…</p></div>';
  setStatus('<span class="spinner"></span>Chargement du tournoi ' + esc(tid) + '…', 'loading');

  try {
    const r = await fetch('/api/tournament?id=' + encodeURIComponent(tid));
    const json = await r.json();
    if (!r.ok) throw new Error(json.error || 'Erreur serveur');

    DATA = json.players;
    const cached = json.cached ? ' (cache)' : '';
    setStatus(DATA.length + ' joueurs · ' + json.rounds + ' ronde(s)' + cached, '');
    playerFieldWrap.style.display = 'flex';
    mainEl.innerHTML = `
      <div class="placeholder">
        <div class="big">♟</div>
        <p>Tournoi chargé · Recherchez un joueur ci-dessus</p>
      </div>`;
  } catch(e) {
    setStatus(e.message, 'error');
    mainEl.innerHTML = `<div class="placeholder"><p style="color:#dc2626">${esc(e.message)}</p></div>`;
  } finally {
    loadBtn.disabled = false;
  }
}

function setStatus(html, cls) {
  statusEl.innerHTML = html;
  statusEl.className = 'status' + (cls ? ' ' + cls : '');
}

// Player search
qEl.addEventListener('input', () => {
  const q = qEl.value.trim().toUpperCase();
  if (!q || !DATA.length) { sugEl.classList.remove('open'); return; }
  const hits = DATA.filter(p => p.name && p.name.toUpperCase().includes(q)).slice(0, 12);
  if (!hits.length) { sugEl.classList.remove('open'); return; }
  sugEl.innerHTML = hits.map(p =>
    `<div class="sug-item" data-idx="${DATA.indexOf(p)}">
      <span class="sug-rank">#${p.rank||'?'}</span>
      <span class="sug-name">${esc(p.name)}</span>
      <span class="sug-elo">${p.elo||''}</span>
    </div>`).join('');
  sugEl.classList.add('open');
  sugEl.querySelectorAll('.sug-item').forEach(el => {
    el.addEventListener('click', () => {
      showPlayer(DATA[+el.dataset.idx]);
      qEl.value = DATA[+el.dataset.idx].name;
      sugEl.classList.remove('open');
    });
  });
});

qEl.addEventListener('keydown', e => {
  if (e.key === 'Enter') {
    const first = sugEl.querySelector('.sug-item');
    if (first) first.click();
  }
});

document.addEventListener('click', e => {
  if (!e.target.closest('.player-field')) sugEl.classList.remove('open');
});

// Helpers
function esc(s){ return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
function resClass(r){ return r==='1'?'res-w':r==='0'?'res-l':r==='½'?'res-d':'res-x'; }
function kpiClass(r){ return r==='1'?'kc-w':r==='0'?'kc-l':r==='½'?'kc-d':'kc-x'; }
function resColor(r){ return r==='1'?'#16a34a':r==='0'?'#dc2626':r==='½'?'#ca8a04':'#94a3b8'; }
function calcScore(rounds){
  let w=0,d=0,l=0;
  rounds.forEach(r=>{ if(r.result==='1')w++; else if(r.result==='½')d++; else if(r.result==='0')l++; });
  return `${w}V / ${d}N / ${l}D`;
}

function showPlayer(p) {
  const rounds = p.rounds || [];
  const echRounds = rounds.filter(r => r.ech && !isNaN(+r.ech));

  const kpiHtml = echRounds.length ? `
    <div class="kpi-row">
      ${echRounds.map(r=>`
        <div class="kpi-chip ${kpiClass(r.result)}">
          <span class="kpi-r">R${r.round}</span>
          <span class="kpi-e">${r.ech}</span>
          <span class="kpi-dot"></span>
        </div>`).join('')}
    </div>
    <div class="kpi-legend">Echiquier par ronde · couleur = résultat (🟢 victoire · 🟡 nulle · 🔴 défaite)</div>
  ` : '<p style="color:#94a3b8;font-style:italic">Pas de données</p>';

  const rowsHtml = rounds.map(r=>`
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
      ${rounds.length?`<table>
        <thead><tr>
          <th>Ronde</th><th>Ech.</th><th>Couleur</th><th>Adversaire</th><th>Cl. Adv.</th><th>Pts avant</th><th>Résultat</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>`:'<p style="color:#94a3b8;font-style:italic">Aucune ronde</p>'}
    </div>
  `;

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
          borderWidth: 2.5, tension: 0.35, fill: true,
          pointBackgroundColor: echRounds.map(r=>resColor(r.result)),
          pointBorderColor: echRounds.map(r=>resColor(r.result)),
          pointRadius: 9, pointHoverRadius: 11,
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
              title: items => { const r=echRounds[items[0].dataIndex]; return `Ronde ${r.round} — Ech. ${r.ech}`; },
              label: item => { const r=echRounds[item.dataIndex]; const res=r.result==='1'?'Victoire':r.result==='0'?'Défaite':r.result==='½'?'Nulle':r.result; return [`vs ${r.opponent||'EXEMPT'}`,res]; }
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


@app.route('/')
def index():
    return HTML


@app.route('/api/tournament')
def api_tournament():
    tid = request.args.get('id', '').strip()
    if not tid:
        return jsonify({'error': 'Paramètre id manquant'}), 400

    # Support both "70442" and "70442/70442" formats
    if '/' in tid:
        path = f"Tournois/Id/{tid}"
    else:
        path = f"Tournois/Id/{tid}/{tid}"

    if tid in _cache:
        players = _cache[tid]
        rounds = max((r['round'] for p in players for r in p.get('rounds', [])), default=0)
        return jsonify({'players': players, 'rounds': rounds, 'cached': True})

    try:
        players = cd.load_tournament(path)
        if not players:
            return jsonify({'error': 'Aucune donnée trouvée pour cet ID'}), 404
        _cache[tid] = players
        rounds = max((r['round'] for p in players for r in p.get('rounds', [])), default=0)
        return jsonify({'players': players, 'rounds': rounds, 'cached': False})
    except Exception as e:
        print(f"Error loading tournament {tid}: {e}", file=sys.stderr)
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f"Starting server on http://localhost:{port}", file=sys.stderr)
    app.run(debug=True, port=port)
