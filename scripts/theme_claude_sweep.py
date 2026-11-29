#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-08-18 Claude Style 浅色化：扫描 ui_v2 页面/索引的内联深色与靛紫硬编码。
   顺序：特殊规则 → 渐变内替换 → color:/background:/border 前缀规则 → rgba → 裸 hex 兜底。
   只处理 ui_v2/pages/*.html 与 ui_v2/index.html（assets 已手写重做，components 已手改）。"""
import re, glob, sys

FILES = sorted(glob.glob('ui_v2/pages/*.html')) + ['ui_v2/index.html']

def apply_specials(s):
    # ── pitch.html 特殊（暗色 sq-factor 行 → 浅色井） ──
    s = s.replace('[style*="color:#5e6ad2"] { color:#aab6fa !important; }',
                  '/* Claude light: 内联强调色已直接改陶土橘，此暗色覆盖规则不再需要 */')
    s = s.replace('background:#1a1a20;border:1px solid rgba(255,255,255,.1)',
                  'background:#F7F6F2;border:1px solid rgba(38,38,36,.08)')
    s = s.replace('color:#ffd76a;font-weight:700;text-shadow:0 0 10px rgba(242,201,76,.35)',
                  'color:#B7791F;font-weight:700;text-shadow:none')
    s = s.replace('color:#ffffff;min-width:86px', 'color:#262624;min-width:86px')
    s = s.replace('color:#c9c9d2">评分 <b style="color:#ffffff">', 'color:#8F8E87">评分 <b style="color:#262624">')
    s = s.replace('background:rgba(139,156,246,.18);color:#aab6fa', 'background:rgba(217,119,87,.14);color:#C15F3C')
    # ── portal.html 特殊（择时趋势计：彩色轨道上保持白/深 pill） ──
    s = s.replace('background:#f4f4f5;\n    transform:translateX(-2px); box-shadow:0 0 12px rgba(255,255,255,.35);',
                  'background:#FFFFFF;\n    transform:translateX(-2px); box-shadow:0 0 12px rgba(255,255,255,.6);')
    s = s.replace("color:#f4f4f5;\n    background:#131316; padding:1px 6px;",
                  "color:#FFFFFF;\n    background:#262624; padding:1px 6px;")
    # 趋势计轨道：红/琥珀/绿保持语义但哑光加深（浅底上可见）
    s = s.replace('background:linear-gradient(90deg, #eb5757 0%, #eb5757 40%, #f2c94c 40%, #f2c94c 60%, #27ae60 60%, #27ae60 100%);',
                  'background:linear-gradient(90deg, #D1493C 0%, #D1493C 40%, #E2A33B 40%, #E2A33B 60%, #3E8E5C 60%, #3E8E5C 100%);')
    # KPI 渐变数字：靛蓝渐变 → 陶土橘暖渐变
    s = s.replace('background:linear-gradient(135deg, #a5b4fc 0%, #5e6ad2 100%);',
                  'background:linear-gradient(135deg, #E8A87C 0%, #D97757 100%);')
    s = s.replace('background:linear-gradient(135deg, #a5b4fc 0%, #5e6ad2 55%, #8b5cf6 100%);',
                  'background:linear-gradient(135deg, #E8A87C 0%, #D97757 55%, #C15F3C 100%);')
    # ── control.html 特殊（hover 白字在浅底上不可读 → 陶土橘字） ──
    s = s.replace('.hz-bulk-btn:hover { border-color:#5e6ad2; color:#fff; }',
                  '.hz-bulk-btn:hover { border-color:#D97757; color:#C15F3C; }')
    s = s.replace('.hz-import-item .go:hover { border-color:#5e6ad2; color:#fff; background:rgba(94,106,210,.2); }',
                  '.hz-import-item .go:hover { border-color:#D97757; color:#C15F3C; background:rgba(217,119,87,.12); }')
    s = s.replace('.hz-modal-close:hover { color:#fff; }', '.hz-modal-close:hover { color:#262624; }')
    s = s.replace('.hz-sess-del:hover { color:#fff; border-color:#ef4444; background:rgba(239,68,68,.25); }',
                  '.hz-sess-del:hover { color:#fff; border-color:#D1493C; background:rgba(209,73,60,.25); }')
    s = s.replace('.hz-msg.agent { align-self:flex-start; background:#1c1c22; border:1px solid #2a2a30; color:#e4e4e7;',
                  '.hz-msg.agent { align-self:flex-start; background:#F7F6F2; border:1px solid #E8E6DF; color:#262624;')
    s = s.replace('.hz-input-row { display:flex; gap:8px; padding:10px 12px; border-top:1px solid #2a2a30; background:#131316; }',
                  '.hz-input-row { display:flex; gap:8px; padding:10px 12px; border-top:1px solid #E8E6DF; background:#FFFFFF; }')
    return s

GRAD_MAP = [
    ('#a5b4fc', '#E8A87C'), ('#aab6fa', '#E8A87C'), ('#4f5ad8', '#D97757'),
    ('#4c5bd6', '#D97757'), ('#7c5cf0', '#C15F3C'), ('#5e6ad2', '#D97757'),
    ('#8b5cf6', '#C15F3C'), ('#a78bfa', '#E8A87C'), ('#f2c94c', '#E2A33B'),
    ('#eb5757', '#C4423A'), ('#27ae60', '#3E8E5C'), ('#4ade80', '#3E8E5C'),
]

def apply_gradients(s):
    def repl(m):
        g = m.group(0)
        for a, b in GRAD_MAP:
            g = g.replace(a, b)
        return g
    return re.sub(r'linear-gradient\([^)]*\)', repl, s)

PREFIXED = [
    ('color:#5e6ad2', 'color:#C15F3C'), ('color:#8b5cf6', 'color:#C15F3C'),
    ('color:#a78bfa', 'color:#C15F3C'), ('color:#aab6fa', 'color:#C15F3C'),
    ('color:#4ade80', 'color:#2F7D4F'), ('color:#27ae60', 'color:#2F7D4F'),
    ('color:#f2c94c', 'color:#B7791F'), ('color:#eb5757', 'color:#D1493C'),
    ('color:#f87171', 'color:#D1493C'), ('color:#ef4444', 'color:#D1493C'),
    ('color:#ffd76a', 'color:#B7791F'), ('color:#fde68a', 'color:#B7791F'),
    ('color:#fca5a5', 'color:#E8A5A0'), ('color:#2d9cdb', 'color:#2D6CDF'),
    ('color:#7dd3fc', 'color:#2D6CDF'), ('color:#f4f4f5', 'color:#262624'),
    ('color:#e4e4e7', 'color:#262624'), ('color:#d4d4d8', 'color:#3D3D3A'),
    ('color:#a1a1aa', 'color:#6E6D66'), ('color:#71717a', 'color:#8F8E87'),
    ('color:#c9c9d2', 'color:#8F8E87'), ('color:#c4c4cd', 'color:#8F8E87'),
    ('color:#52525b', 'color:#8F8E87'), ('color:#dcd4ff', 'color:#C15F3C'),
    ('color:#ea580c', 'color:#C15F3C'), ('color:#c0392b', 'color:#D1493C'),
    ('accent-color:#5e6ad2', 'accent-color:#D97757'),
    ('border-color:#5e6ad2', 'border-color:#D97757'),
    ('solid #5e6ad2', 'solid #D97757'),
    ('background:#5e6ad2', 'background:#D97757'),
    ('background:#8b5cf6', 'background:#A84F2E'),
    ('background:#f2c94c', 'background:#E2A33B'),
    ('background:#27ae60', 'background:#3E8E5C'),
    ('background:#4ade80', 'background:#3E8E5C'),
    ('background:#eb5757', 'background:#D1493C'),
    ('background:#ef4444', 'background:#D1493C'),
    ('background:#131316', 'background:#FFFFFF'),
    ('background:#16161a', 'background:#F7F6F2'),
    ('background:#1c1c22', 'background:#EFEEE8'),
    ('background:#111114', 'background:#F5F4F0'),
    ('background:#0f0f12', 'background:#FFFFFF'),
    ('background:#0a0a0b', 'background:#FAF9F5'),
    ('background:#050a18', 'background:#FFFFFF'),
    ('background:#1d1d28', 'background:#FFFFFF'),
    ('background:#26262c', 'background:#FFFFFF'),
    ('background:#3a3a44', 'background:#D9D6CD'),
]

RGBA = [
    ('rgba(94,106,210,', 'rgba(217,119,87,'), ('rgba(139,92,246,', 'rgba(193,95,60,'),
    ('rgba(167,139,250,', 'rgba(217,119,87,'), ('rgba(139,156,246,', 'rgba(217,119,87,'),
    ('rgba(242,201,76,', 'rgba(183,121,31,'), ('rgba(39,174,96,', 'rgba(47,125,79,'),
    ('rgba(235,87,87,', 'rgba(209,73,60,'), ('rgba(74,222,128,', 'rgba(62,142,92,'),
    ('rgba(45,156,219,', 'rgba(45,108,223,'), ('rgba(239,68,68,', 'rgba(209,73,60,'),
    ('rgba(255,255,255,.08)', 'rgba(38,38,36,.08)'), ('rgba(255,255,255,.06)', 'rgba(38,38,36,.06)'),
    ('rgba(255,255,255,.05)', 'rgba(38,38,36,.05)'),
]

BARE = [
    ('#ea580c33', '#D977574D'), ('#C0392B33', '#D1493C4D'), ('#b7791f33', '#B7791F4D'),
    ('#2a2a30', '#D9D6CD'), ('#3f3f46', '#D9D6CD'), ('#3a3a44', '#D9D6CD'),
    ('#52525b', '#8F8E87'), ('#f4f4f5', '#262624'), ('#d4d4d8', '#3D3D3A'),
    ('#a1a1aa', '#6E6D66'), ('#e4e4e7', '#262624'), ('#71717a', '#8F8E87'),
    ('#c9c9d2', '#8F8E87'), ('#c4c4cd', '#8F8E87'), ('#2d9cdb', '#2D6CDF'),
    ('#7dd3fc', '#2D6CDF'), ('#4ade80', '#2F7D4F'), ('#27ae60', '#2F7D4F'),
    ('#f2c94c', '#B7791F'), ('#eb5757', '#D1493C'), ('#f87171', '#D1493C'),
    ('#ef4444', '#D1493C'), ('#ffd76a', '#B7791F'), ('#fde68a', '#B7791F'),
    ('#fca5a5', '#E8A5A0'), ('#dcd4ff', '#C15F3C'), ('#ea580c', '#C15F3C'),
    ('#c0392b', '#D1493C'), ('#a78bfa', '#C15F3C'), ('#aab6fa', '#C15F3C'),
    ('#5e6ad2', '#D97757'), ('#8b5cf6', '#C15F3C'), ('#131316', '#FFFFFF'),
    ('#16161a', '#F7F6F2'), ('#1c1c22', '#EFEEE8'), ('#111114', '#F5F4F0'),
    ('#0f0f12', '#FFFFFF'), ('#0a0a0b', '#FAF9F5'), ('#050a18', '#FFFFFF'),
    ('#1d1d28', '#FFFFFF'), ('#26262c', '#FFFFFF'), ('#1a1a20', '#F7F6F2'),
]

for fp in FILES:
    with open(fp, encoding='utf-8') as f:
        s = f.read()
    before = s
    s = apply_specials(s)
    s = apply_gradients(s)
    for a, b in PREFIXED:
        s = s.replace(a, b)
    for a, b in RGBA:
        s = s.replace(a, b)
    for a, b in BARE:
        s = s.replace(a, b)
    if s != before:
        with open(fp, 'w', encoding='utf-8') as f:
            f.write(s)
        print('swept', fp)
    else:
        print('unchanged', fp)
print('done')
