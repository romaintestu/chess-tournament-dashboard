#!/usr/bin/env python3
"""
Serveur Flask – Dashboard de tournoi d'échecs
Usage: python app.py
Ouvrir: http://localhost:5000
"""
from flask import Flask, jsonify, request
import chess_dashboard as cd
import anthropic
import sqlite3
import json as json_lib
import os
import sys

app = Flask(__name__)

# Simple cache mémoire  { tournament_id: [players] }
_cache: dict[str, list] = {}

# ---------------------------------------------------------------------------
# Base de données SQLite
# ---------------------------------------------------------------------------
DB_PATH = os.path.join(os.path.dirname(__file__), 'chess_history.db')


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS tournaments (
                ext_id TEXT PRIMARY KEY,
                rounds INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_ext_id TEXT NOT NULL,
                round INTEGER NOT NULL,
                board INTEGER,
                white_name TEXT NOT NULL,
                white_elo INTEGER,
                black_name TEXT NOT NULL,
                black_elo INTEGER,
                result TEXT,
                comment TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(tournament_ext_id, round, white_name, black_name)
            );
            CREATE INDEX IF NOT EXISTS idx_white ON games(white_name);
            CREATE INDEX IF NOT EXISTS idx_black ON games(black_name);
        ''')


init_db()


def save_tournament_to_db(tid: str, players: list, num_rounds: int):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            'INSERT OR IGNORE INTO tournaments (ext_id, rounds) VALUES (?, ?)',
            (tid, num_rounds)
        )
        for p in players:
            for r in p.get('rounds', []):
                if r.get('color') != 'Blanc' or not r.get('opponent'):
                    continue
                try:
                    elo_w = int(p.get('elo') or 0) or None
                except (ValueError, TypeError):
                    elo_w = None
                try:
                    elo_b = int(r.get('opponent_elo') or 0) or None
                except (ValueError, TypeError):
                    elo_b = None
                ech = r.get('ech', '')
                board = int(ech) if str(ech).isdigit() else None
                conn.execute('''
                    INSERT OR IGNORE INTO games
                    (tournament_ext_id, round, board, white_name, white_elo,
                     black_name, black_elo, result)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (tid, r['round'], board, p['name'], elo_w,
                      r['opponent'], elo_b, r.get('result', '')))


def attach_game_ids(tid: str, players: list):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            'SELECT id, round, white_name, black_name, comment FROM games WHERE tournament_ext_id=?',
            (tid,)
        ).fetchall()
    lookup = {(r['round'], r['white_name'], r['black_name']): dict(r) for r in rows}
    for p in players:
        for r in p.get('rounds', []):
            if not r.get('opponent'):
                continue
            if r.get('color') == 'Blanc':
                key = (r['round'], p['name'], r['opponent'])
            else:
                key = (r['round'], r['opponent'], p['name'])
            if key in lookup:
                r['game_id'] = lookup[key]['id']
                r['comment'] = lookup[key]['comment']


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

.input-panel{background:#fff;padding:14px 32px;border-bottom:1px solid #e2e8f0;display:flex;flex-wrap:wrap;align-items:flex-end;gap:14px;position:sticky;top:0;z-index:100;box-shadow:0 2px 10px rgba(0,0,0,.07)}
.field{display:flex;flex-direction:column;gap:5px}
.field label{font-size:.72rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:.05em}
.field input{padding:8px 13px;border:2px solid #e2e8f0;border-radius:8px;font-size:.92rem;outline:none;min-width:200px;transition:border-color .2s;background:#fff}
.field input:focus{border-color:#4361ee}
.field.search-field{position:relative;flex:1;min-width:220px}
.btn{padding:8px 20px;border-radius:8px;border:none;font-size:.9rem;font-weight:600;cursor:pointer;transition:all .2s;white-space:nowrap;align-self:flex-end}
.btn-primary{background:#4361ee;color:#fff}
.btn-primary:hover{background:#3451d1}
.btn-primary:disabled{background:#c7d2fe;cursor:default}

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

.tabs{background:#fff;border-bottom:2px solid #e2e8f0;padding:0 32px;display:none;gap:0}
.tabs.visible{display:flex}
.tab{padding:12px 20px;font-size:.9rem;font-weight:600;color:#94a3b8;cursor:pointer;border-bottom:3px solid transparent;margin-bottom:-2px;transition:all .18s;user-select:none}
.tab:hover{color:#4361ee}
.tab.active{color:#4361ee;border-bottom-color:#4361ee}

main{padding:24px 32px;max-width:1200px;margin:0 auto}

.placeholder{text-align:center;padding:80px 20px;color:#94a3b8}
.placeholder .big{font-size:56px;margin-bottom:12px}
.placeholder p{font-size:1.05rem}

.player-hdr{margin-bottom:22px}
.player-name{font-size:1.75rem;font-weight:800;color:#1a1a2e;line-height:1.1}
.player-meta{font-size:.88rem;color:#64748b;margin-top:5px}

.stats-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:14px;margin-bottom:22px}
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
th{text-align:left;padding:9px 12px;font-size:.76rem;color:#94a3b8;text-transform:uppercase;letter-spacing:.05em;border-bottom:2px solid #e2e8f0;font-weight:600;white-space:nowrap;cursor:pointer;user-select:none}
th:hover{color:#4361ee}
th .sort-icon{margin-left:4px;opacity:.4}
th.sorted .sort-icon{opacity:1;color:#4361ee}
td{padding:10px 12px;font-size:.88rem;border-bottom:1px solid #f1f5f9;vertical-align:middle}
tr:last-child td{border-bottom:none}
tbody tr:hover td{background:#fafbff}

.rnd{font-weight:700;color:#4361ee}
.ech-pill{display:inline-block;padding:3px 11px;border-radius:20px;font-size:.8rem;font-weight:700;background:#eef2ff;color:#4361ee}
.col-blanc{display:inline-block;padding:2px 8px;border-radius:4px;font-size:.75rem;font-weight:600;background:#f8fafc;border:1px solid #e2e8f0;color:#475569}
.col-noir{display:inline-block;padding:2px 8px;border-radius:4px;font-size:.75rem;font-weight:600;background:#1e293b;color:#fff}

.res{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:50%;font-weight:700;font-size:.8rem}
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

.club-hdr{margin-bottom:18px}
.club-name{font-size:1.5rem;font-weight:800;color:#1a1a2e}
.club-meta{font-size:.88rem;color:#64748b;margin-top:4px}
.club-stats-row{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:20px}
.club-stat{background:#fff;border-radius:10px;padding:14px 18px;box-shadow:0 2px 8px rgba(0,0,0,.06);display:flex;flex-direction:column;gap:4px;min-width:100px}
.club-stat .lbl{font-size:.72rem;color:#94a3b8;text-transform:uppercase;letter-spacing:.05em}
.club-stat .val{font-size:1.4rem;font-weight:800}
.club-stat.win .val{color:#16a34a}
.club-stat.draw .val{color:#ca8a04}
.club-stat.loss .val{color:#dc2626}
.club-stat.blue .val{color:#4361ee}
.player-link{color:#4361ee;cursor:pointer;font-weight:600;text-decoration:none}
.player-link:hover{text-decoration:underline}

.score-bar{display:flex;height:6px;border-radius:3px;overflow:hidden;gap:1px;min-width:60px}
.score-bar .sb-w{background:#16a34a}
.score-bar .sb-d{background:#ca8a04}
.score-bar .sb-l{background:#dc2626}

.spinner{display:inline-block;width:14px;height:14px;border:2px solid #c7d2fe;border-top-color:#4361ee;border-radius:50%;animation:spin .7s linear infinite;vertical-align:middle;margin-right:6px}
@keyframes spin{to{transform:rotate(360deg)}}

/* H2H badge & comments */
.h2h-badge{display:inline-block;padding:1px 7px;border-radius:10px;font-size:.7rem;font-weight:700;background:#eef2ff;color:#4361ee;cursor:pointer;margin-left:6px;white-space:nowrap;vertical-align:middle}
.h2h-badge:hover{background:#4361ee;color:#fff}
.comment-btn{background:none;border:none;cursor:pointer;font-size:.95rem;opacity:.3;transition:opacity .15s;padding:2px 4px;line-height:1}
.comment-btn:hover{opacity:.8}
.comment-btn.has-comment{opacity:1;color:#4361ee}

/* History section */
.hist-row{padding:9px 0;border-bottom:1px solid #f1f5f9;display:flex;align-items:flex-start;gap:10px;font-size:.87rem}
.hist-row:last-child{border-bottom:none}
.hist-tourn{font-size:.72rem;color:#94a3b8;margin-top:2px}
.hist-comment{font-size:.78rem;color:#64748b;margin-top:3px;font-style:italic}

/* Win-rate bar */
.wr-bar{display:flex;height:5px;border-radius:3px;overflow:hidden;min-width:50px;gap:1px}
.wr-bar .wr-w{background:#16a34a}
.wr-bar .wr-d{background:#ca8a04}
.wr-bar .wr-l{background:#dc2626}

/* PGN tab */
.pgn-wrap{max-width:1100px}
.pgn-output{width:100%;min-height:220px;padding:14px;border-radius:10px;font-family:'Courier New',monospace;font-size:.83rem;background:#f8fafc;border:2px solid #e2e8f0;color:#1a1a2e;line-height:1.7;resize:vertical;outline:none}
.pgn-output:focus{border-color:#4361ee}
.pgn-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:14px}
.btn-copy{background:#f1f5f9;color:#475569;border:1px solid #e2e8f0}
.btn-copy:hover{background:#e2e8f0}
.btn-copy.copied{background:#dcfce7;color:#16a34a;border-color:#bbf7d0}
.drop-zone{border:2px dashed #c7d2fe;border-radius:12px;padding:40px 20px;text-align:center;cursor:pointer;transition:all .2s;background:#fafbff;position:relative}
.drop-zone:hover,.drop-zone.drag-over{border-color:#4361ee;background:#eef2ff}
.drop-zone input[type=file]{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.drop-zone .dz-icon{font-size:40px;margin-bottom:10px}
.drop-zone .dz-text{font-size:.95rem;color:#64748b}
.drop-zone .dz-text strong{color:#4361ee}
.drop-zone .dz-sub{font-size:.78rem;color:#94a3b8;margin-top:4px}
.img-preview{margin-top:14px;display:none}
/* Multi-photo preview grid */
.preview-grid{display:flex;gap:10px;flex-wrap:wrap}
.preview-item{position:relative;flex-shrink:0}
.preview-item img{height:130px;width:auto;border-radius:8px;border:2px solid #e2e8f0;display:block;object-fit:cover}
.preview-remove{position:absolute;top:4px;right:4px;background:rgba(0,0,0,.55);color:#fff;border:none;border-radius:50%;width:20px;height:20px;cursor:pointer;font-size:13px;line-height:20px;text-align:center;padding:0}
.preview-remove:hover{background:rgba(220,38,38,.8)}
.preview-num{position:absolute;bottom:4px;left:6px;background:rgba(0,0,0,.45);color:#fff;font-size:.68rem;font-weight:700;padding:1px 5px;border-radius:4px}
/* PGN split layout */
.pgn-split{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
.pgn-side-photos{display:flex;gap:8px;overflow-x:auto;padding-bottom:4px;margin-bottom:2px}
.pgn-side-photos img{height:150px;width:auto;border-radius:8px;border:2px solid #e2e8f0;cursor:zoom-in;flex-shrink:0;transition:border-color .15s}
.pgn-side-photos img:hover{border-color:#4361ee}
.pgn-field-label{font-size:.72rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px}
/* Analysis */
.analysis-summary{font-size:.92rem;line-height:1.65;color:#1a1a2e;margin-bottom:20px;padding:14px 16px;background:#f8fafc;border-radius:10px;border-left:3px solid #4361ee}
.analysis-group-title{font-size:.75rem;font-weight:700;color:#94a3b8;text-transform:uppercase;letter-spacing:.07em;margin-bottom:12px}
.analysis-move{display:flex;align-items:flex-start;gap:12px;padding:10px 0;border-bottom:1px solid #f1f5f9}
.analysis-move:last-child{border-bottom:none}
.move-badge{display:inline-block;padding:3px 10px;border-radius:6px;font-family:'Courier New',monospace;font-size:.82rem;font-weight:700;background:#eef2ff;color:#4361ee;white-space:nowrap;flex-shrink:0}
.move-badge.tp{background:#fff7ed;color:#c2410c}
.analysis-move-text{font-size:.88rem;color:#475569;line-height:1.5}
@media(max-width:720px){.pgn-split{grid-template-columns:1fr}}

/* Modal */
.modal-overlay{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:1000;display:flex;align-items:center;justify-content:center;padding:20px}
.modal{background:#fff;border-radius:16px;padding:28px;max-width:580px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.2);max-height:82vh;display:flex;flex-direction:column}
.modal-title{font-size:1.05rem;font-weight:700;color:#1a1a2e;margin-bottom:18px;flex-shrink:0}
.modal-body{overflow-y:auto;flex:1}
.modal-textarea{width:100%;min-height:110px;padding:12px;border:2px solid #e2e8f0;border-radius:8px;font-size:.9rem;resize:vertical;outline:none;font-family:inherit;line-height:1.5}
.modal-textarea:focus{border-color:#4361ee}
.modal-footer{display:flex;gap:8px;justify-content:flex-end;margin-top:16px;flex-shrink:0}
.modal-kpis{display:flex;gap:10px;margin-bottom:16px;flex-wrap:wrap;flex-shrink:0}
.modal-kpi{padding:8px 14px;border-radius:8px;font-weight:700;font-size:.9rem}

@media(max-width:640px){
  header,main,.input-panel,.tabs{padding-left:16px;padding-right:16px}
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
    <input id="tid" type="text" placeholder="ex: 70442" spellcheck="false">
  </div>
  <button class="btn btn-primary" id="loadBtn" onclick="loadTournament()">Charger</button>

  <div class="field search-field" id="playerFieldWrap" style="display:none">
    <label>Joueur</label>
    <input id="q" type="text" placeholder="Rechercher un joueur…" autocomplete="off" spellcheck="false">
    <div class="suggestions" id="sug"></div>
  </div>

  <div class="field search-field" id="clubFieldWrap" style="display:none">
    <label>Club</label>
    <input id="clubQ" type="text" placeholder="Rechercher un club…" autocomplete="off" spellcheck="false">
    <div class="suggestions" id="clubSug"></div>
  </div>

  <div class="field search-field" id="histFieldWrap" style="display:none">
    <label>Joueur (historique)</label>
    <input id="histQ" type="text" placeholder="Nom du joueur…" autocomplete="off" spellcheck="false">
    <div class="suggestions" id="histSug"></div>
  </div>

  <span class="status" id="status"></span>
</div>

<div class="tabs visible" id="tabs">
  <div class="tab" id="tabJoueur" onclick="switchTab('joueur')" style="display:none">♟ Joueur</div>
  <div class="tab" id="tabClub" onclick="switchTab('club')" style="display:none">🏫 Club</div>
  <div class="tab" id="tabHistory" onclick="switchTab('history')">📊 Historique</div>
  <div class="tab active" id="tabPgn" onclick="switchTab('pgn')">📷 PGN</div>
</div>

<main id="main">
  <!-- PGN view -->
  <div id="pgnView" style="display:none" class="pgn-wrap">
    <div class="section">
      <div class="sec-title"><span class="sec-dot"></span>Clé API Anthropic</div>
      <div style="font-size:.8rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:.05em;margin-bottom:8px">
        Clé API (<a href="https://console.anthropic.com/settings/keys" target="_blank" style="color:#4361ee">console.anthropic.com</a>)
      </div>
      <div style="display:flex;gap:8px;align-items:center">
        <input id="apiKeyInput" type="password" placeholder="sk-ant-…" autocomplete="off" spellcheck="false"
          style="flex:1;padding:8px 13px;border:2px solid #e2e8f0;border-radius:8px;font-size:.92rem;outline:none;font-family:monospace"
          oninput="saveApiKey()">
        <span id="apiKeyStatus" style="font-size:.8rem;color:#94a3b8"></span>
      </div>
    </div>
    <div class="section">
      <div class="sec-title"><span class="sec-dot"></span>Convertir une note manuscrite en PGN</div>
      <div class="drop-zone" id="dropZone">
        <input type="file" id="pgnFile" accept="image/*" multiple onchange="onFileSelected(this)">
        <div class="dz-icon">📷</div>
        <div class="dz-text">Glisse tes photos ici ou <strong>clique pour choisir</strong></div>
        <div class="dz-sub">Plusieurs photos acceptées — recto/verso, pages multiples</div>
      </div>
      <div class="img-preview" id="imgPreview">
        <div class="preview-grid" id="previewGrid"></div>
      </div>
      <div class="pgn-actions">
        <button class="btn btn-primary" id="pgnBtn" onclick="convertPgn()" disabled>Convertir en PGN</button>
        <span class="status" id="pgnStatus"></span>
      </div>
    </div>
    <div class="section" id="pgnResultSection" style="display:none">
      <div class="sec-title"><span class="sec-dot"></span>PGN généré</div>
      <div class="pgn-split">
        <div class="pgn-split-photo">
          <div class="pgn-field-label">Photos de référence</div>
          <div class="pgn-side-photos" id="pgnSidePhotos"></div>
        </div>
        <div>
          <div class="pgn-field-label">PGN — éditable</div>
          <textarea class="pgn-output" id="pgnOutput" spellcheck="false"></textarea>
          <div class="pgn-actions">
            <button class="btn btn-primary" id="analyzeBtn" onclick="analyzeGame()">🔍 Analyser avec Claude</button>
            <button class="btn btn-copy" id="copyBtn" onclick="copyPgn()">Copier le PGN</button>
            <span style="font-size:.78rem;color:#94a3b8">Modifiable · chess.com / lichess</span>
          </div>
        </div>
      </div>
    </div>
    <div class="section" id="analysisSection" style="display:none">
      <div class="sec-title"><span class="sec-dot"></span>Analyse Claude</div>
      <div id="analysisBody"></div>
    </div>
  </div>

  <!-- History view -->
  <div id="historyView">
    <div class="placeholder">
      <div class="big">📊</div>
      <p>Recherchez un joueur dans le champ ci-dessus pour voir son historique</p>
    </div>
  </div>

  <!-- Tournament view (Joueur + Club tabs) -->
  <div id="tournamentView" style="display:none">
    <div class="placeholder">
      <div class="big">♟</div>
      <p>Recherchez un joueur ci-dessus</p>
    </div>
  </div>
</main>

<!-- Modal -->
<div class="modal-overlay" id="modalOverlay" style="display:none" onclick="closeModalOutside(event)">
  <div class="modal" id="modalBox">
    <div class="modal-title" id="modalTitle"></div>
    <div class="modal-body" id="modalBody"></div>
    <div class="modal-footer" id="modalFooter"></div>
  </div>
</div>

<script>
let DATA = [];
let chart = null;
let activeTab = 'history';
const commentCache = {};

const tidEl           = document.getElementById('tid');
const loadBtn         = document.getElementById('loadBtn');
const qEl             = document.getElementById('q');
const sugEl           = document.getElementById('sug');
const clubQEl         = document.getElementById('clubQ');
const clubSugEl       = document.getElementById('clubSug');
const histQEl         = document.getElementById('histQ');
const histSugEl       = document.getElementById('histSug');
const statusEl        = document.getElementById('status');
const playerFieldWrap = document.getElementById('playerFieldWrap');
const clubFieldWrap   = document.getElementById('clubFieldWrap');
const histFieldWrap   = document.getElementById('histFieldWrap');
const pgnView         = document.getElementById('pgnView');
const tournamentView  = document.getElementById('tournamentView');
const historyView     = document.getElementById('historyView');

tidEl.addEventListener('keydown', e => { if(e.key==='Enter') loadTournament(); });

// ---------------------------------------------------------------------------
// Load tournament
// ---------------------------------------------------------------------------
async function loadTournament() {
  const tid = tidEl.value.trim();
  if (!tid) { setStatus('Entrez un ID de tournoi', 'error'); return; }

  loadBtn.disabled = true;
  playerFieldWrap.style.display = 'none';
  clubFieldWrap.style.display = 'none';
  qEl.value = ''; clubQEl.value = '';
  setStatus('<span class="spinner"></span>Chargement du tournoi ' + esc(tid) + '…', 'loading');

  try {
    const r = await fetch('/api/tournament?id=' + encodeURIComponent(tid));
    const json = await r.json();
    if (!r.ok) throw new Error(json.error || 'Erreur serveur');
    DATA = json.players;
    const cached = json.cached ? ' (cache)' : '';
    setStatus(DATA.length + ' joueurs · ' + json.rounds + ' ronde(s)' + cached, '');
    document.getElementById('tabJoueur').style.display = '';
    document.getElementById('tabClub').style.display = '';
    switchTab('joueur');
  } catch(e) {
    setStatus(e.message, 'error');
  } finally {
    loadBtn.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Tab switching
// ---------------------------------------------------------------------------
function switchTab(tab) {
  activeTab = tab;
  ['joueur','club','history','pgn'].forEach(t =>
    document.getElementById('tab' + t[0].toUpperCase() + t.slice(1))?.classList.toggle('active', t === tab)
  );

  pgnView.style.display       = tab === 'pgn'     ? '' : 'none';
  historyView.style.display   = tab === 'history' ? '' : 'none';
  tournamentView.style.display= (tab === 'joueur' || tab === 'club') ? '' : 'none';

  playerFieldWrap.style.display = tab === 'joueur'  ? 'flex' : 'none';
  clubFieldWrap.style.display   = tab === 'club'    ? 'flex' : 'none';
  histFieldWrap.style.display   = tab === 'history' ? 'flex' : 'none';

  if (tab === 'joueur') {
    tournamentView.innerHTML = `<div class="placeholder"><div class="big">♟</div><p>Recherchez un joueur ci-dessus</p></div>`;
  } else if (tab === 'club') {
    tournamentView.innerHTML = `<div class="placeholder"><div class="big">🏫</div><p>Recherchez un club ci-dessus</p></div>`;
  }
}

// Init: show history tab on load
switchTab('history');

// ---------------------------------------------------------------------------
// Player search (tournament)
// ---------------------------------------------------------------------------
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
qEl.addEventListener('keydown', e => { if(e.key==='Enter'){ const f=sugEl.querySelector('.sug-item'); if(f) f.click(); }});
document.addEventListener('click', e => {
  if (!e.target.closest('.search-field')) {
    sugEl.classList.remove('open');
    clubSugEl.classList.remove('open');
    histSugEl.classList.remove('open');
  }
});

// ---------------------------------------------------------------------------
// Club search
// ---------------------------------------------------------------------------
function getClubs() {
  const map = {};
  DATA.forEach(p => { if (!p.club) return; map[p.club] = (map[p.club]||0)+1; });
  return Object.entries(map).sort((a,b) => b[1]-a[1]);
}
clubQEl.addEventListener('input', () => {
  const q = clubQEl.value.trim().toUpperCase();
  if (!DATA.length) return;
  const hits = (q ? getClubs().filter(([c]) => c.toUpperCase().includes(q)) : getClubs()).slice(0, 15);
  if (!hits.length) { clubSugEl.classList.remove('open'); return; }
  clubSugEl.innerHTML = hits.map(([club, count]) =>
    `<div class="sug-item" data-club="${esc(club)}">
      <span class="sug-name">${esc(club)}</span>
      <span class="sug-elo">${count} joueur${count>1?'s':''}</span>
    </div>`).join('');
  clubSugEl.classList.add('open');
  clubSugEl.querySelectorAll('.sug-item').forEach(el => {
    el.addEventListener('click', () => { showClub(el.dataset.club); clubQEl.value = el.dataset.club; clubSugEl.classList.remove('open'); });
  });
});
clubQEl.addEventListener('keydown', e => { if(e.key==='Enter'){ const f=clubSugEl.querySelector('.sug-item'); if(f) f.click(); }});
clubQEl.addEventListener('focus', () => { if(!clubQEl.value) clubQEl.dispatchEvent(new Event('input')); });

// ---------------------------------------------------------------------------
// History player search (from DB)
// ---------------------------------------------------------------------------
histQEl.addEventListener('input', async () => {
  const q = histQEl.value.trim();
  if (!q) { histSugEl.classList.remove('open'); return; }
  try {
    const r = await fetch('/api/db-players?q=' + encodeURIComponent(q));
    const json = await r.json();
    const players = json.players;
    if (!players.length) { histSugEl.classList.remove('open'); return; }
    histSugEl.innerHTML = players.map(name =>
      `<div class="sug-item"><span class="sug-name">${esc(name)}</span></div>`
    ).join('');
    histSugEl.classList.add('open');
    histSugEl.querySelectorAll('.sug-item').forEach((el, i) => {
      el.addEventListener('click', () => {
        histQEl.value = players[i];
        histSugEl.classList.remove('open');
        showHistory(players[i]);
      });
    });
  } catch(e) {}
});
histQEl.addEventListener('keydown', e => {
  if (e.key === 'Enter') {
    const f = histSugEl.querySelector('.sug-item');
    if (f) f.click();
    else if (histQEl.value.trim()) showHistory(histQEl.value.trim());
  }
});

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function esc(s){ return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
function resClass(r){ return r==='1'?'res-w':r==='0'?'res-l':r==='½'?'res-d':'res-x'; }
function kpiClass(r){ return r==='1'?'kc-w':r==='0'?'kc-l':r==='½'?'kc-d':'kc-x'; }
function resColor(r){ return r==='1'?'#16a34a':r==='0'?'#dc2626':r==='½'?'#ca8a04':'#94a3b8'; }
function resLabel(r){ return r==='1'?'Victoire':r==='0'?'Défaite':r==='½'?'Nulle':r||'—'; }
function fmtScore(n){ return n%1===0 ? String(n) : n.toFixed(1).replace('.5','½'); }

function calcStats(rounds) {
  let w=0, d=0, l=0;
  rounds.forEach(r => { if(r.result==='1')w++; else if(r.result==='½')d++; else if(r.result==='0')l++; });
  const played = rounds.filter(r => ['1','0','½'].includes(r.result));
  const last = played.length ? played[played.length-1] : null;
  return { w, d, l, last };
}

// ---------------------------------------------------------------------------
// History tab
// ---------------------------------------------------------------------------
async function showHistory(name) {
  historyView.innerHTML = `<div class="placeholder"><span class="spinner"></span><p style="margin-top:12px">Chargement de l'historique…</p></div>`;
  try {
    const r = await fetch('/api/player-history?name=' + encodeURIComponent(name));
    const json = await r.json();
    const games = json.games;

    const played = games.filter(g => ['1','0','½'].includes(g.result));
    const wins   = played.filter(g => g.result === '1').length;
    const draws  = played.filter(g => g.result === '½').length;
    const losses = played.filter(g => g.result === '0').length;
    const score  = wins + draws * 0.5;
    const winRate = played.length ? Math.round(wins / played.length * 100) : 0;
    const uniqOpponents = new Set(games.map(g => g.opponent)).size;
    const uniqTournaments = new Set(games.map(g => g.tournament)).size;

    // Group by opponent
    const byOpp = {};
    games.forEach(g => {
      if (!byOpp[g.opponent]) byOpp[g.opponent] = [];
      byOpp[g.opponent].push(g);
    });

    let oppRows = Object.entries(byOpp).map(([opp, gs]) => {
      const w = gs.filter(g => g.result === '1').length;
      const d = gs.filter(g => g.result === '½').length;
      const l = gs.filter(g => g.result === '0').length;
      const sc = w + d * 0.5;
      const last = gs[gs.length - 1];
      const avgElo = gs.reduce((s,g) => s + (g.opponent_elo||0), 0) / gs.length;
      return { opp, gs, w, d, l, sc, last, count: gs.length, avgElo: Math.round(avgElo)||null };
    });
    oppRows.sort((a, b) => b.count - a.count || b.sc - a.sc);

    const tableRows = oppRows.map(({opp, gs, w, d, l, sc, last, count, avgElo}) => {
      const tot = w+d+l || 1;
      const bW = Math.round(w/tot*100), bD = Math.round(d/tot*100);
      return `<tr>
        <td>
          <span class="player-link" data-player="${esc(name)}" data-opp="${esc(opp)}"
            onclick="openOpponentModal(this.dataset.player, this.dataset.opp)">${esc(opp)}</span>
          ${avgElo ? `<div style="font-size:.75rem;color:#94a3b8">ELO moy. ${avgElo}</div>` : ''}
        </td>
        <td style="font-weight:700;color:#4361ee;text-align:center">${count}</td>
        <td style="color:#16a34a;font-weight:700;text-align:center">${w}</td>
        <td style="color:#ca8a04;font-weight:700;text-align:center">${d}</td>
        <td style="color:#dc2626;font-weight:700;text-align:center">${l}</td>
        <td style="font-weight:600;text-align:center">${fmtScore(sc)}</td>
        <td>
          <div class="wr-bar">
            <div class="wr-w" style="flex:${bW}"></div>
            <div class="wr-d" style="flex:${bD}"></div>
            <div class="wr-l" style="flex:${100-bW-bD}"></div>
          </div>
        </td>
        <td>${last ? `<span class="res ${resClass(last.result)}">${last.result}</span>` : '—'}</td>
      </tr>`;
    }).join('');

    historyView.innerHTML = `
      <div class="player-hdr">
        <div class="player-name">${esc(name)}</div>
        <div class="player-meta">${uniqTournaments} tournoi${uniqTournaments>1?'s':''} · ${uniqOpponents} adversaire${uniqOpponents>1?'s':''} différent${uniqOpponents>1?'s':''}</div>
      </div>
      <div class="stats-row">
        <div class="card blue"><div class="lbl">Parties jouées</div><div class="val">${played.length}</div></div>
        <div class="card"><div class="lbl">Victoires</div><div class="val" style="color:#16a34a">${wins}</div></div>
        <div class="card"><div class="lbl">Nulles</div><div class="val" style="color:#ca8a04">${draws}</div></div>
        <div class="card"><div class="lbl">Défaites</div><div class="val" style="color:#dc2626">${losses}</div></div>
        <div class="card green"><div class="lbl">Score total</div><div class="val">${fmtScore(score)}</div><div class="sub">/ ${played.length} pts</div></div>
        <div class="card"><div class="lbl">Taux de victoire</div><div class="val" style="font-size:1.4rem">${winRate}%</div></div>
        <div class="card"><div class="lbl">Tournois</div><div class="val" style="font-size:1.4rem">${uniqTournaments}</div></div>
      </div>
      <div class="section">
        <div class="sec-title"><span class="sec-dot"></span>Adversaires rencontrés</div>
        ${oppRows.length ? `<table>
          <thead><tr>
            <th>Adversaire</th>
            <th style="text-align:center">Rencontres</th>
            <th style="text-align:center">V</th>
            <th style="text-align:center">N</th>
            <th style="text-align:center">D</th>
            <th style="text-align:center">Score</th>
            <th>Bilan</th>
            <th>Dernier</th>
          </tr></thead>
          <tbody>${tableRows}</tbody>
        </table>` : '<p style="color:#94a3b8;font-style:italic">Aucune partie enregistrée en base de données.<br>Chargez un tournoi d\'abord.</p>'}
      </div>
    `;
  } catch(e) {
    historyView.innerHTML = `<div class="placeholder"><p style="color:#dc2626">${esc(e.message)}</p></div>`;
  }
}

async function openOpponentModal(playerName, opponentName) {
  openModal(
    `${esc(playerName)} <span style="color:#94a3b8;font-weight:400">vs</span> ${esc(opponentName)}`,
    '<div style="color:#94a3b8"><span class="spinner"></span> Chargement…</div>',
    ''
  );
  try {
    const r = await fetch('/api/player-history?name=' + encodeURIComponent(playerName));
    const json = await r.json();
    const games = json.games.filter(g => g.opponent === opponentName);
    const mb = document.getElementById('modalBody');
    if (!games.length) {
      mb.innerHTML = '<p style="color:#94a3b8">Aucune partie trouvée.</p>';
      return;
    }
    const w = games.filter(g => g.result==='1').length;
    const d = games.filter(g => g.result==='½').length;
    const l = games.filter(g => g.result==='0').length;
    const score = w + d*0.5;

    mb.innerHTML = `
      <div class="modal-kpis">
        <div class="modal-kpi" style="background:#f0fdf4;color:#16a34a">${w} Victoire${w>1?'s':''}</div>
        <div class="modal-kpi" style="background:#fefce8;color:#ca8a04">${d} Nulle${d>1?'s':''}</div>
        <div class="modal-kpi" style="background:#fff5f5;color:#dc2626">${l} Défaite${l>1?'s':''}</div>
        <div class="modal-kpi" style="background:#eef2ff;color:#4361ee">Score ${fmtScore(score)}/${games.length}</div>
      </div>
      ${games.map(g => `
        <div class="hist-row">
          <span class="res ${resClass(g.result)}" style="flex-shrink:0">${g.result||'?'}</span>
          <div style="flex:1">
            <div style="font-weight:500">
              Tournoi <strong>${esc(g.tournament)}</strong>
              ${g.tournament_date ? `<span style="font-size:.75rem;color:#94a3b8;font-weight:400"> · ${g.tournament_date.substring(0,10)}</span>` : ''}
            </div>
            <div class="hist-tourn">
              R${g.round}${g.board?' · Ech.'+g.board:''}
              · <span class="${g.color==='Blanc'?'col-blanc':'col-noir'}" style="font-size:.7rem">${g.color}</span>
              ${g.opponent_elo?' · ELO adv. '+g.opponent_elo:''}
              · ${resLabel(g.result)}
            </div>
            ${g.comment?`<div class="hist-comment">💬 ${esc(g.comment)}</div>`:''}
          </div>
          ${g.id!=null?`<button class="comment-btn ${g.comment?'has-comment':''}"
            data-game-id="${g.id}" data-opponent="${esc(opponentName)}"
            title="${esc(g.comment||'Ajouter un commentaire')}"
            onclick="openCommentModal(${g.id}, this.dataset.opponent)">💬</button>`:''}
        </div>`).join('')}
    `;
  } catch(e) {
    document.getElementById('modalBody').innerHTML = `<p style="color:#dc2626">${esc(e.message)}</p>`;
  }
}

// ---------------------------------------------------------------------------
// Show player (tournament tab)
// ---------------------------------------------------------------------------
function showPlayer(p) {
  const rounds = p.rounds || [];
  const echRounds = rounds.filter(r => r.ech && !isNaN(+r.ech));
  const { w, d, l } = calcStats(rounds);
  const tid = tidEl.value.trim();

  rounds.forEach(r => { if (r.game_id != null) commentCache[r.game_id] = r.comment || ''; });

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

  const rowsHtml = rounds.map(r => {
    const hasComment = !!(r.comment && r.comment.trim());
    const commentBtn = r.game_id != null
      ? `<button class="comment-btn ${hasComment?'has-comment':''}"
           data-game-id="${r.game_id}" data-opponent="${esc(r.opponent||'')}"
           title="${esc(r.comment||'Ajouter un commentaire')}"
           onclick="openCommentModal(${r.game_id}, this.dataset.opponent)">💬</button>`
      : '—';
    return `
    <tr>
      <td><span class="rnd">R${r.round}</span></td>
      <td><span class="ech-pill">${r.ech||'—'}</span></td>
      <td><span class="${r.color==='Blanc'?'col-blanc':'col-noir'}">${r.color}</span></td>
      <td>
        <div class="opp-name">
          ${esc(r.opponent||'EXEMPT')}
          ${r.opponent?`<span class="h2h-badge" id="h2h-r${r.round}"
            data-player="${esc(p.name)}" data-opponent="${esc(r.opponent)}"
            onclick="openH2hModal(this.dataset.player, this.dataset.opponent, '${esc(tid)}')"
            style="display:none">…</span>`:''}
        </div>
        ${r.opponent_elo?`<div class="opp-sub">ELO ${r.opponent_elo}</div>`:''}
      </td>
      <td>${r.opponent_rank?'#'+r.opponent_rank:'—'}</td>
      <td>${r.pts||'—'}</td>
      <td><span class="res ${resClass(r.result)}">${r.result}</span></td>
      <td>${commentBtn}</td>
    </tr>`;
  }).join('');

  tournamentView.innerHTML = `
    <div class="player-hdr">
      <div class="player-name">${esc(p.name)}</div>
      <div class="player-meta">ELO ${p.elo||'?'} · ${esc(p.club||'')} · ${rounds.length} ronde(s)
        <span style="margin-left:10px">
          <span class="player-link" style="font-size:.82rem" onclick="goToHistory('${esc(p.name)}')">📊 Voir historique complet</span>
        </span>
      </div>
    </div>
    <div class="stats-row">
      <div class="card blue"><div class="lbl">Classement Général</div><div class="val">${p.rank?'#'+p.rank:'—'}</div><div class="sub">sur ${DATA.length} joueurs</div></div>
      <div class="card"><div class="lbl">Points</div><div class="val">${p.pts||'—'}</div><div class="sub">score tournoi</div></div>
      ${p.cat?`<div class="card"><div class="lbl">Catégorie</div><div class="val" style="font-size:1.1rem">${esc(p.cat)}</div><div class="sub">Rang: ${p.cat_rank?'#'+p.cat_rank:'—'}</div></div>`:''}
      <div class="card"><div class="lbl">Bilan</div><div class="val" style="font-size:1rem;padding-top:6px">${w}V / ${d}N / ${l}D</div><div class="sub">V / Nulles / D</div></div>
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
          <th>Ronde</th><th>Ech.</th><th>Couleur</th><th>Adversaire</th><th>Cl. Adv.</th><th>Pts avant</th><th>Résultat</th><th>💬</th>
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
          borderColor: '#4361ee', backgroundColor: 'rgba(67,97,238,.07)',
          borderWidth: 2.5, tension: 0.35, fill: true,
          pointBackgroundColor: echRounds.map(r=>resColor(r.result)),
          pointBorderColor: echRounds.map(r=>resColor(r.result)),
          pointRadius: 9, pointHoverRadius: 11,
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        scales: {
          y: { reverse: true, title:{display:true,text:'N° Echiquier (1 = meilleur)'}, ticks:{precision:0,stepSize:1}, grid:{color:'#f1f5f9'} },
          x: { grid:{display:false} }
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: {
            title: items => { const r=echRounds[items[0].dataIndex]; return `Ronde ${r.round} — Ech. ${r.ech}`; },
            label: item => { const r=echRounds[item.dataIndex]; return [`vs ${r.opponent||'EXEMPT'}`, resLabel(r.result)]; }
          }}
        }
      }
    });
  }

  // Async: update h2h badges
  fetch('/api/player-history?name=' + encodeURIComponent(p.name))
    .then(r => r.json())
    .then(json => {
      const h2hMap = {};
      json.games.forEach(g => {
        if (g.tournament === tid) return;
        if (!h2hMap[g.opponent]) h2hMap[g.opponent] = 0;
        h2hMap[g.opponent]++;
      });
      rounds.forEach(r => {
        if (!r.opponent) return;
        const el = document.getElementById('h2h-r' + r.round);
        if (!el) return;
        const count = h2hMap[r.opponent] || 0;
        if (count > 0) { el.textContent = count + '×'; el.style.display = ''; }
      });
    })
    .catch(() => {});

  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function goToHistory(name) {
  switchTab('history');
  histQEl.value = name;
  showHistory(name);
}

// ---------------------------------------------------------------------------
// Show club
// ---------------------------------------------------------------------------
let clubSortCol = 'rank';
let clubSortAsc = true;
let currentClubName = '';

function showClub(clubName) {
  currentClubName = clubName;
  if (chart) { chart.destroy(); chart = null; }
  renderClub();
}

function renderClub() {
  const players = DATA.filter(p => p.club === currentClubName);
  if (!players.length) {
    tournamentView.innerHTML = `<div class="placeholder"><p>Aucun joueur trouvé pour ce club.</p></div>`;
    return;
  }
  const rows = players.map(p => {
    const { w, d, l, last } = calcStats(p.rounds || []);
    return { p, w, d, l, last };
  });
  const totW = rows.reduce((s,r)=>s+r.w,0);
  const totD = rows.reduce((s,r)=>s+r.d,0);
  const totL = rows.reduce((s,r)=>s+r.l,0);
  rows.sort((a, b) => {
    let va, vb;
    switch(clubSortCol) {
      case 'rank': va=+(a.p.rank||9999); vb=+(b.p.rank||9999); break;
      case 'elo':  va=+(a.p.elo||0);     vb=+(b.p.elo||0);     break;
      case 'pts':  va=parseFloat((a.p.pts||'0').replace('½','.5')); vb=parseFloat((b.p.pts||'0').replace('½','.5')); break;
      case 'w':    va=a.w; vb=b.w; break;
      case 'd':    va=a.d; vb=b.d; break;
      case 'l':    va=a.l; vb=b.l; break;
      default:     va=+(a.p.rank||9999); vb=+(b.p.rank||9999);
    }
    return clubSortAsc ? va-vb : vb-va;
  });
  function sortTh(col, label) {
    const active = col===clubSortCol, icon=active?(clubSortAsc?'↑':'↓'):'↕';
    return `<th class="${active?'sorted':''}" onclick="setClubSort('${col}')">${label} <span class="sort-icon">${icon}</span></th>`;
  }
  const tableRows = rows.map(({p,w,d,l,last}) => {
    const t=w+d+l||1, bW=Math.round(w/t*100), bD=Math.round(d/t*100);
    return `<tr>
      <td><strong>${p.rank?'#'+p.rank:'—'}</strong></td>
      <td>
        <span class="player-link" onclick="switchToPlayer('${esc(p.name)}')">${esc(p.name)}</span>
        ${p.cat?`<div style="font-size:.75rem;color:#94a3b8">${esc(p.cat)}${p.cat_rank?' · #'+p.cat_rank:''}</div>`:''}
      </td>
      <td>${p.elo||'—'}</td>
      <td><strong>${p.pts||'—'}</strong></td>
      <td style="color:#16a34a;font-weight:700">${w}</td>
      <td style="color:#ca8a04;font-weight:700">${d}</td>
      <td style="color:#dc2626;font-weight:700">${l}</td>
      <td><div class="score-bar"><div class="sb-w" style="flex:${bW}"></div><div class="sb-d" style="flex:${bD}"></div><div class="sb-l" style="flex:${100-bW-bD}"></div></div></td>
      <td>${last?`<span class="res ${resClass(last.result)}" title="R${last.round} vs ${last.opponent||''}">${last.result}</span>`:'—'}</td>
    </tr>`;
  }).join('');
  tournamentView.innerHTML = `
    <div class="club-hdr">
      <div class="club-name">🏫 ${esc(currentClubName)}</div>
      <div class="club-meta">${players.length} joueur${players.length>1?'s':''} · cliquez sur un nom pour voir le détail</div>
    </div>
    <div class="club-stats-row">
      <div class="club-stat blue"><div class="lbl">Joueurs</div><div class="val">${players.length}</div></div>
      <div class="club-stat win"><div class="lbl">Victoires</div><div class="val">${totW}</div></div>
      <div class="club-stat draw"><div class="lbl">Nulles</div><div class="val">${totD}</div></div>
      <div class="club-stat loss"><div class="lbl">Défaites</div><div class="val">${totL}</div></div>
    </div>
    <div class="section" style="padding:0;overflow:hidden">
      <table>
        <thead><tr>${sortTh('rank','Pl.')}<th>Joueur</th>${sortTh('elo','ELO')}${sortTh('pts','Pts')}${sortTh('w','V')}${sortTh('d','N')}${sortTh('l','D')}<th>Bilan</th><th>Dernier</th></tr></thead>
        <tbody>${tableRows}</tbody>
      </table>
    </div>`;
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function setClubSort(col) {
  if (clubSortCol===col) clubSortAsc=!clubSortAsc; else { clubSortCol=col; clubSortAsc=col==='rank'; }
  renderClub();
}

function switchToPlayer(name) {
  const p = DATA.find(p => p.name === name);
  if (!p) return;
  switchTab('joueur');
  qEl.value = name;
  showPlayer(p);
}

function setStatus(html, cls) {
  statusEl.innerHTML = html;
  statusEl.className = 'status' + (cls ? ' ' + cls : '');
}

// ---------------------------------------------------------------------------
// Modal
// ---------------------------------------------------------------------------
function openModal(title, bodyHtml, footerHtml) {
  document.getElementById('modalTitle').innerHTML = title;
  document.getElementById('modalBody').innerHTML = bodyHtml;
  document.getElementById('modalFooter').innerHTML = footerHtml || '';
  document.getElementById('modalOverlay').style.display = 'flex';
  setTimeout(() => document.querySelector('#modalBox textarea')?.focus(), 60);
}
function closeModal() { document.getElementById('modalOverlay').style.display = 'none'; }
function closeModalOutside(e) { if (e.target===document.getElementById('modalOverlay')) closeModal(); }
document.addEventListener('keydown', e => { if (e.key==='Escape') closeModal(); });

// ---------------------------------------------------------------------------
// Comment modal
// ---------------------------------------------------------------------------
function openCommentModal(gameId, opponentName) {
  const current = commentCache[gameId] || '';
  openModal(
    `Commentaire — vs ${esc(opponentName)}`,
    `<textarea class="modal-textarea" id="commentTA">${esc(current)}</textarea>`,
    `<button class="btn btn-primary" onclick="saveComment(${gameId})">Enregistrer</button>
     <button class="btn" style="background:#f1f5f9;color:#475569;border:none" onclick="closeModal()">Annuler</button>`
  );
}
async function saveComment(gameId) {
  const comment = document.getElementById('commentTA').value;
  try {
    await fetch('/api/comment', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ game_id: gameId, comment })
    });
    commentCache[gameId] = comment;
    document.querySelectorAll(`[data-game-id="${gameId}"]`).forEach(btn => {
      btn.classList.toggle('has-comment', !!comment.trim());
      btn.title = comment || 'Ajouter un commentaire';
    });
  } catch(e) { alert('Erreur: ' + e.message); }
  closeModal();
}

// ---------------------------------------------------------------------------
// H2H modal (from tournament round table)
// ---------------------------------------------------------------------------
async function openH2hModal(playerName, opponentName, currentTid) {
  openModal(
    `Historique — ${esc(playerName)} vs ${esc(opponentName)}`,
    '<div style="color:#94a3b8"><span class="spinner"></span> Chargement…</div>',
    ''
  );
  try {
    const r = await fetch('/api/player-history?name=' + encodeURIComponent(playerName));
    const json = await r.json();
    const games = json.games.filter(g => g.opponent === opponentName && g.tournament !== currentTid);
    const mb = document.getElementById('modalBody');
    if (!games.length) {
      mb.innerHTML = '<p style="color:#94a3b8">Aucune partie dans les autres tournois.</p>';
      return;
    }
    const w=games.filter(g=>g.result==='1').length;
    const d=games.filter(g=>g.result==='½').length;
    const l=games.filter(g=>g.result==='0').length;
    mb.innerHTML = `
      <div class="modal-kpis">
        <div class="modal-kpi" style="background:#f0fdf4;color:#16a34a">${w} V</div>
        <div class="modal-kpi" style="background:#fefce8;color:#ca8a04">${d} N</div>
        <div class="modal-kpi" style="background:#fff5f5;color:#dc2626">${l} D</div>
      </div>
      ${games.map(g=>`<div class="hist-row">
        <span class="res ${resClass(g.result)}" style="flex-shrink:0">${g.result||'?'}</span>
        <div style="flex:1">
          <div>Tournoi <strong>${esc(g.tournament)}</strong>${g.tournament_date?` · <span style="color:#94a3b8;font-size:.8rem">${g.tournament_date.substring(0,10)}</span>`:''}</div>
          <div class="hist-tourn">R${g.round}${g.board?' · Ech.'+g.board:''} · ${g.color}${g.opponent_elo?' · ELO '+g.opponent_elo:''} · ${resLabel(g.result)}</div>
          ${g.comment?`<div class="hist-comment">💬 ${esc(g.comment)}</div>`:''}
        </div>
      </div>`).join('')}`;
  } catch(e) {
    document.getElementById('modalBody').innerHTML = `<p style="color:#dc2626">${esc(e.message)}</p>`;
  }
}

// ---------------------------------------------------------------------------
// API key
// ---------------------------------------------------------------------------
function saveApiKey() {
  const key = document.getElementById('apiKeyInput').value.trim();
  if (key) localStorage.setItem('anthropic_api_key', key);
  else localStorage.removeItem('anthropic_api_key');
  updateApiKeyStatus();
}
function updateApiKeyStatus() {
  const key = localStorage.getItem('anthropic_api_key') || '';
  const el = document.getElementById('apiKeyStatus');
  if (key.startsWith('sk-')) { el.textContent='✓ clé enregistrée'; el.style.color='#16a34a'; }
  else { el.textContent=key?'⚠ format inattendu':''; el.style.color='#ca8a04'; }
}
window.addEventListener('DOMContentLoaded', () => {
  const saved = localStorage.getItem('anthropic_api_key')||'';
  if (saved) document.getElementById('apiKeyInput').value = saved;
  updateApiKeyStatus();
});

// ---------------------------------------------------------------------------
// PGN conversion (multi-photo)
// ---------------------------------------------------------------------------
let pgnFilesData = []; // [{ base64, mediaType, dataUrl }]

function onFileSelected(input) {
  const newFiles = Array.from(input.files).filter(f => f.type.startsWith('image/'));
  if (!newFiles.length) return;
  let loaded = 0;
  newFiles.forEach(file => {
    const reader = new FileReader();
    reader.onload = e => {
      const dataUrl = e.target.result;
      pgnFilesData.push({ base64: dataUrl.split(',')[1], mediaType: file.type || 'image/jpeg', dataUrl });
      loaded++;
      if (loaded === newFiles.length) renderPreviews();
    };
    reader.readAsDataURL(file);
  });
  input.value = ''; // reset so same file can be added again if needed
}

function renderPreviews() {
  const grid = document.getElementById('previewGrid');
  document.getElementById('imgPreview').style.display = pgnFilesData.length ? '' : 'none';
  grid.innerHTML = pgnFilesData.map((f, i) => `
    <div class="preview-item">
      <img src="${f.dataUrl}" alt="Photo ${i+1}">
      <button class="preview-remove" onclick="removePhoto(${i})" title="Supprimer">×</button>
      <div class="preview-num">${i+1}</div>
    </div>`).join('');
  document.getElementById('pgnBtn').disabled = pgnFilesData.length === 0;
  setPgnStatus('', '');
}

function removePhoto(i) {
  pgnFilesData.splice(i, 1);
  renderPreviews();
}

const dropZone = document.getElementById('dropZone');
dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
dropZone.addEventListener('drop', e => {
  e.preventDefault(); dropZone.classList.remove('drag-over');
  const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('image/'));
  if (!files.length) return;
  const dt = new DataTransfer();
  files.forEach(f => dt.items.add(f));
  const input = document.getElementById('pgnFile');
  input.files = dt.files;
  onFileSelected(input);
});
async function convertPgn() {
  if (!pgnFilesData.length) { setPgnStatus('Ajoute au moins une photo', 'error'); return; }
  const apiKey = localStorage.getItem('anthropic_api_key') || '';
  if (!apiKey) { setPgnStatus('Entre ta clé API Anthropic ci-dessus', 'error'); return; }
  const btn = document.getElementById('pgnBtn');
  const resultSection = document.getElementById('pgnResultSection');
  btn.disabled = true; resultSection.style.display = 'none';
  const n = pgnFilesData.length;
  setPgnStatus(`<span class="spinner"></span>Lecture de ${n} photo${n>1?'s':''} en cours…`, 'loading');
  try {
    const r = await fetch('/api/pgn', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        images: pgnFilesData.map(f => ({ base64: f.base64, media_type: f.mediaType })),
        api_key: apiKey
      })
    });
    const json = await r.json();
    if (!r.ok) throw new Error(json.error || 'Erreur serveur');
    document.getElementById('pgnOutput').value = json.pgn;
    // Populate side photo strip
    document.getElementById('pgnSidePhotos').innerHTML = pgnFilesData.map((f, i) =>
      `<img src="${f.dataUrl}" alt="Photo ${i+1}" onclick="window.open(this.src)" title="Photo ${i+1} — clic pour agrandir">`
    ).join('');
    resultSection.style.display = '';
    document.getElementById('analysisSection').style.display = 'none';
    document.getElementById('copyBtn').textContent = 'Copier le PGN';
    document.getElementById('copyBtn').className = 'btn btn-copy';
    setPgnStatus('', '');
  } catch(e) { setPgnStatus(e.message, 'error'); }
  finally { btn.disabled = false; }
}
function copyPgn() {
  navigator.clipboard.writeText(document.getElementById('pgnOutput').value).then(() => {
    const btn = document.getElementById('copyBtn');
    btn.textContent='Copié !'; btn.className='btn btn-copy copied';
    setTimeout(()=>{ btn.textContent='Copier le PGN'; btn.className='btn btn-copy'; }, 2000);
  });
}
async function analyzeGame() {
  const pgn = document.getElementById('pgnOutput').value.trim();
  if (!pgn) { setPgnStatus('Le PGN est vide', 'error'); return; }
  const apiKey = localStorage.getItem('anthropic_api_key') || '';
  if (!apiKey) { setPgnStatus('Entre ta clé API Anthropic', 'error'); return; }

  const btn = document.getElementById('analyzeBtn');
  const section = document.getElementById('analysisSection');
  const body = document.getElementById('analysisBody');
  btn.disabled = true;
  section.style.display = '';
  body.innerHTML = '<span class="spinner"></span><span style="color:#94a3b8;font-size:.9rem"> Analyse en cours…</span>';

  try {
    const r = await fetch('/api/analyze-pgn', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ pgn, api_key: apiKey })
    });
    const json = await r.json();
    if (!r.ok) throw new Error(json.error || 'Erreur serveur');
    const a = json.analysis;

    const movesHtml = (a.interesting_moves || []).map(m => `
      <div class="analysis-move">
        <span class="move-badge">${esc(m.move)}</span>
        <span class="analysis-move-text">${esc(m.explanation)}</span>
      </div>`).join('');

    const tp = a.turning_point || {};
    body.innerHTML = `
      <div class="analysis-summary">${esc(a.summary || '')}</div>
      ${movesHtml ? `
        <div class="analysis-group-title" style="margin-top:18px">Coups intéressants</div>
        <div style="margin-bottom:18px">${movesHtml}</div>` : ''}
      ${tp.move ? `
        <div class="analysis-group-title">Tournant de la partie</div>
        <div class="analysis-move">
          <span class="move-badge tp">${esc(tp.move)}</span>
          <span class="analysis-move-text">${esc(tp.explanation || '')}</span>
        </div>` : ''}
    `;
  } catch(e) {
    body.innerHTML = `<p style="color:#dc2626">${esc(e.message)}</p>`;
  } finally {
    btn.disabled = false;
  }
}

function setPgnStatus(html, cls) {
  const el = document.getElementById('pgnStatus');
  el.innerHTML = html; el.className = 'status'+(cls?' '+cls:'');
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

    if '/' in tid:
        path = f"Tournois/Id/{tid}"
    else:
        path = f"Tournois/Id/{tid}/{tid}"

    if tid in _cache:
        players = _cache[tid]
    else:
        try:
            players = cd.load_tournament(path)
            if not players:
                return jsonify({'error': 'Aucune donnée trouvée pour cet ID'}), 404
            _cache[tid] = players
        except Exception as e:
            print(f"Error loading tournament {tid}: {e}", file=sys.stderr)
            return jsonify({'error': str(e)}), 500

    num_rounds = max((r['round'] for p in players for r in p.get('rounds', [])), default=0)
    save_tournament_to_db(tid, players, num_rounds)
    attach_game_ids(tid, players)
    cached = tid in _cache
    return jsonify({'players': players, 'rounds': num_rounds, 'cached': cached})


@app.route('/api/player-history')
def api_player_history():
    name = request.args.get('name', '').strip()
    if not name:
        return jsonify({'error': 'Paramètre name manquant'}), 400
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute('''
            SELECT g.id, g.tournament_ext_id,
                   COALESCE(t.created_at, '') as tournament_date,
                   g.round, g.board,
                   g.white_name, g.white_elo, g.black_name, g.black_elo,
                   g.result, g.comment
            FROM games g
            LEFT JOIN tournaments t ON t.ext_id = g.tournament_ext_id
            WHERE g.white_name = ? OR g.black_name = ?
            ORDER BY t.created_at, g.round
        ''', (name, name)).fetchall()
    games = []
    for r in rows:
        is_white = r['white_name'] == name
        opponent = r['black_name'] if is_white else r['white_name']
        opp_elo  = r['black_elo']  if is_white else r['white_elo']
        result   = r['result'] or ''
        if not is_white:
            result = '0' if result=='1' else ('1' if result=='0' else result)
        games.append({
            'id': r['id'],
            'tournament': r['tournament_ext_id'],
            'tournament_date': r['tournament_date'],
            'round': r['round'],
            'board': r['board'],
            'color': 'Blanc' if is_white else 'Noir',
            'opponent': opponent,
            'opponent_elo': opp_elo,
            'result': result,
            'comment': r['comment'] or '',
        })
    return jsonify({'games': games, 'name': name})


@app.route('/api/db-players')
def api_db_players():
    q = request.args.get('q', '').strip()
    with sqlite3.connect(DB_PATH) as conn:
        if q:
            pattern = f'%{q}%'
            rows = conn.execute(
                'SELECT DISTINCT white_name AS name FROM games WHERE white_name LIKE ? '
                'UNION SELECT DISTINCT black_name FROM games WHERE black_name LIKE ? '
                'ORDER BY name LIMIT 20',
                (pattern, pattern)
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT DISTINCT white_name AS name FROM games '
                'UNION SELECT DISTINCT black_name FROM games '
                'ORDER BY name LIMIT 50'
            ).fetchall()
    return jsonify({'players': [r[0] for r in rows]})


@app.route('/api/comment', methods=['POST'])
def api_comment():
    data = request.get_json(force=True) or {}
    game_id = data.get('game_id')
    comment = data.get('comment', '')
    if game_id is None:
        return jsonify({'error': 'game_id manquant'}), 400
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('UPDATE games SET comment=? WHERE id=?', (comment, game_id))
    return jsonify({'ok': True})


@app.route('/api/analyze-pgn', methods=['POST'])
def api_analyze_pgn():
    data = request.get_json(force=True) or {}
    pgn = data.get('pgn', '').strip()
    api_key = data.get('api_key', '').strip()
    if not pgn:
        return jsonify({'error': 'PGN manquant'}), 400
    if not api_key:
        return jsonify({'error': 'Clé API manquante'}), 400
    try:
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model='claude-opus-4-5',
            max_tokens=1500,
            system=(
                'You are a chess expert providing concise game analysis in French. '
                'Respond ONLY with a valid JSON object — no markdown, no text outside the JSON. '
                'The JSON must have exactly these fields:\n'
                '- "summary": string, 2-3 sentences describing the game (French)\n'
                '- "interesting_moves": array of exactly 3 objects, each with '
                '"move" (e.g. "15. Cf6+") and "explanation" (1-2 sentences, French)\n'
                '- "turning_point": object with "move" and "explanation" (French)\n'
                'Be precise about move numbers. Keep explanations concise.'
            ),
            messages=[{
                'role': 'user',
                'content': f"Analyse cette partie d'échecs :\n\n{pgn}"
            }],
        )
        text = message.content[0].text.strip()
        # Strip markdown fences if Claude wrapped the JSON anyway
        if text.startswith('```'):
            text = text.split('```')[1]
            if text.startswith('json'):
                text = text[4:]
        analysis = json_lib.loads(text)
        return jsonify({'analysis': analysis})
    except json_lib.JSONDecodeError:
        # Fallback: return raw text as summary
        return jsonify({'analysis': {'summary': text, 'interesting_moves': [], 'turning_point': {}}})
    except Exception as e:
        print(f"Analysis error: {e}", file=sys.stderr)
        return jsonify({'error': str(e)}), 500


@app.route('/api/pgn', methods=['POST'])
def api_pgn():
    data = request.get_json(force=True) or {}
    api_key = data.get('api_key', '').strip()
    if not api_key:
        return jsonify({'error': "Clé API Anthropic manquante — entre-la dans l'interface"}), 400

    # Accept either images[] array or legacy single image_data
    images = data.get('images') or []
    if not images:
        img = data.get('image_data', '').strip()
        if img:
            images = [{'base64': img, 'media_type': data.get('media_type', 'image/jpeg')}]
    if not images:
        return jsonify({'error': 'Aucune image fournie'}), 400

    try:
        client = anthropic.Anthropic(api_key=api_key)
        # Build content: one image block per photo + instruction text
        content = []
        for img in images:
            content.append({
                'type': 'image',
                'source': {
                    'type': 'base64',
                    'media_type': img.get('media_type', 'image/jpeg'),
                    'data': img['base64'],
                },
            })
        n = len(images)
        content.append({
            'type': 'text',
            'text': (
                f'Lis {"ces " + str(n) + " feuilles" if n > 1 else "cette feuille"} de notation '
                f'manuscrite{"s" if n > 1 else ""} (dans l\'ordre) et génère le PGN complet correspondant.'
            ),
        })
        message = client.messages.create(
            model='claude-opus-4-5',
            max_tokens=2048,
            system=(
                'You are a chess expert and PGN formatter. '
                'Read the handwritten chess game notation in the image(s) and convert it to valid standard PGN '
                'importable into chess.com and lichess. '
                'If multiple images are provided, they are pages of the same game in order. '
                'The notation may be in French descriptive (P4R, CR3F, FxP…), algebraic, or a mix. '
                'Output ONLY the raw PGN text, no explanation, no markdown, no code fences. '
                'Include standard PGN headers ([Event], [Site], [Date], [Round], [White], [Black], [Result]) '
                'using "?" for unknown values. '
                'Ensure the move list is in standard algebraic notation (SAN).'
            ),
            messages=[{'role': 'user', 'content': content}],
        )
        return jsonify({'pgn': message.content[0].text.strip()})
    except Exception as e:
        print(f"PGN conversion error: {e}", file=sys.stderr)
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f"Starting server on http://localhost:{port}", file=sys.stderr)
    app.run(debug=True, port=port)
