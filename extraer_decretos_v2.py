#!/usr/bin/env python3
"""Inventario experimental de Asamblea. Python 3.10+.
Instalar: python -m pip install requests beautifulsoup4 truststore
Prueba: python extraer_decretos_v2.py --anio 1974 --limite 2
Completo: python extraer_decretos_v2.py --descargar
No determina vigencia jurídica. Selectores pendientes de validación en vivo.
"""
import argparse
import csv
import hashlib
import json
import logging
import re
import sqlite3
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urldefrag

try:
    import truststore
except ImportError:
    raise SystemExit('Instale dependencias: py -m pip install requests beautifulsoup4 truststore')
truststore.inject_into_ssl()

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = 'https://www.asamblea.gob.sv/leyes-y-decretos/decretos-por-anios'

def clean(value):
    return ' '.join(value.split())

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFD', clean(value).lower())
                   if unicodedata.category(c) != 'Mn').rstrip(':').strip()

LABELS = {
    'fecha de emision': 'fecha_emision', 'numero del decreto': 'numero_decreto',
    'no. decreto': 'numero_decreto', 'materia': 'materia',
    'sub-materia': 'submateria', 'submateria': 'submateria',
    'rama del derecho': 'rama_derecho', 'no. diario oficial': 'diario_oficial',
    'numero de tomo': 'tomo', 'fecha de publicacion': 'fecha_publicacion',
}

def links(soup, base):
    for a in soup.select('a[href], [data-al-modal-url]'):
        # El sitio guarda la URL de ficha seguida del selector del modal.
        target = a.get('data-al-modal-url', '').split()
        target = target[0] if target else a.get('href', '')
        u = urldefrag(urljoin(base, target))[0]
        if urlsplit(u).scheme in ('http', 'https'):
            yield a, u

def parse_detail(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    # La ventana del sitio carga solamente esta región de la ficha.
    # Evita incorporar documentos del encabezado, como avisos de subasta.
    soup = soup.select_one('#asamblea-contenido') or soup
    data, raw = {}, {}
    for table in soup.select('table'):
        rows = [tr.find_all(['td', 'th'], recursive=False) for tr in table.select('tr')]
        # Both label/value pairs and a header row followed by a value row.
        for i, cells in enumerate(rows):
            for j, cell in enumerate(cells):
                label = norm(cell.get_text(' ', strip=True))
                if label not in LABELS:
                    continue
                value = ''
                if j + 1 < len(cells) and norm(cells[j+1].get_text(' ', strip=True)) not in LABELS:
                    value = clean(cells[j+1].get_text(' ', strip=True))
                elif i + 1 < len(rows) and j < len(rows[i+1]):
                    value = clean(rows[i+1][j].get_text(' ', strip=True))
                if value:
                    data[LABELS[label]] = value
                    raw[clean(cell.get_text(' ', strip=True))] = value
    for heading in soup.find_all(['h1', 'h2', 'h3', 'h4', 'div', 'p']):
        if norm(heading.get_text(' ', strip=True)) == 'resumen':
            nxt = heading.find_next_sibling()
            if nxt:
                data['resumen'] = clean(nxt.get_text(' ', strip=True))
                break
    data['documentos'] = list(dict.fromkeys(
        u for a, u in links(soup, url)
        if urlsplit(u).path.lower().endswith('.pdf') or 'descargar' in norm(a.get_text())))
    data['campos_originales'] = raw
    return data

class Collector:
    def __init__(self, args):
        self.args = args
        self.out = Path(args.salida)
        self.out.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers['User-Agent'] = 'InventarioLegislativo/0.1 (consulta documental)'
        self.session.mount('https://', HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])))
        self.db = sqlite3.connect(self.out / 'decretos.sqlite')
        self.db.execute('CREATE TABLE IF NOT EXISTS decretos (url TEXT PRIMARY KEY, anio INTEGER, titulo TEXT, datos TEXT, capturado TEXT)')
        self.errors = 0

    def fetch(self, url):
        time.sleep(self.args.pausa)
        r = self.session.get(url, timeout=(15, 60))
        r.raise_for_status()
        return r

    def html(self, url):
        r = self.fetch(url)
        if 'html' not in r.headers.get('Content-Type', '').lower():
            raise ValueError('La página no es HTML: ' + url)
        path = self.out / 'html'
        path.mkdir(exist_ok=True)
        (path / (hashlib.sha256(url.encode()).hexdigest() + '.html')).write_text(r.text, encoding='utf-8')
        return r.text

    def error(self, url, exc):
        self.errors += 1
        logging.error('%s: %s', url, exc)

    def download(self, url):
        folder = self.out / 'pdf'
        folder.mkdir(exist_ok=True)
        target = folder / (hashlib.sha256(url.encode()).hexdigest() + '.pdf')
        if target.exists():
            return str(target)
        r = self.fetch(url)
        if not r.content.startswith(b'%PDF-'):
            raise ValueError('El enlace no devolvió un PDF válido: ' + url)
        temp = target.with_suffix('.part')
        temp.write_bytes(r.content)
        temp.replace(target)
        return str(target)

    def run(self):
        index = BeautifulSoup(self.html(BASE), 'html.parser')
        years = {}
        for a, u in links(index, BASE):
            text = clean(a.get_text())
            if re.fullmatch(r'(18|19|20)\d{2}', text) and urlsplit(u).netloc == urlsplit(BASE).netloc:
                years[int(text)] = u
        if not years:
            raise ValueError('No se detectaron enlaces de años. Revise HTML; podría requerir JavaScript.')
        if self.args.anio:
            years = {y: u for y, u in years.items() if y in self.args.anio}
            if not years:
                raise ValueError('Los años solicitados no aparecen en el índice.')
        count = 0
        for year, start in sorted(years.items(), reverse=True):
            queue, visited, fingerprints = [start], set(), set()
            while queue:
                url = queue.pop(0)
                if url in visited:
                    continue
                if len(visited) >= self.args.max_paginas:
                    self.error(url, 'Límite de páginas alcanzado; año incompleto')
                    break
                visited.add(url)
                try:
                    html = self.html(url)
                    digest = hashlib.sha256(html.encode()).hexdigest()
                    if digest in fingerprints:
                        self.error(url, 'Página repetida; revisar paginación')
                        continue
                    fingerprints.add(digest)
                    soup = BeautifulSoup(html, 'html.parser')
                    cards = soup.select('.card, .list-group-item, .decreto, article')
                    seen, entries = set(), []
                    for card in cards:
                        text = clean(card.get_text(' ', strip=True))
                        if not re.search(r'No\.?\s*Decreto\s*:\s*\d+', text, re.I):
                            continue
                        title_node = card.select_one('.card-body')
                        title = clean(title_node.get_text(' ', strip=True)) if title_node else text
                        candidates = [(a, u) for a, u in links(card, url)
                                      if urlsplit(u).netloc == urlsplit(BASE).netloc and u != url
                                      and not urlsplit(u).path.lower().endswith('.pdf')]
                        if not candidates:
                            self.error(url, 'Tarjeta sin enlace a ficha: ' + text)
                        for a, detail in candidates:
                            if detail not in seen:
                                seen.add(detail)
                                entries.append((title, detail))
                    if not entries:
                        self.error(url, 'No se detectaron fichas. Revisar selectores o JavaScript.')
                    for title, detail in entries:
                        row = self.db.execute('SELECT datos FROM decretos WHERE url=?', (detail,)).fetchone()
                        try:
                            if row and not self.args.actualizar:
                                data = json.loads(row[0])
                            else:
                                data = parse_detail(self.html(detail), detail)
                                if not data.get('numero_decreto') or not data.get('fecha_emision'):
                                    raise ValueError('Ficha no reconocida: faltan número o fecha')
                            if self.args.descargar:
                                paths = dict(data.get('archivos', {}))
                                for document in data['documentos']:
                                    try:
                                        paths[document] = self.download(document)
                                    except Exception as exc:
                                        self.error(document, exc)
                                data['archivos'] = paths
                            self.db.execute('INSERT OR REPLACE INTO decretos VALUES (?,?,?,?,?)',
                                (detail, year, title, json.dumps(data, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
                            self.db.commit()
                            count += 1
                            logging.info('%s | %s | %s', year, data['numero_decreto'], title)
                            if self.args.limite and count >= self.args.limite:
                                return
                        except Exception as exc:
                            self.error(detail, exc)
                    for a, nxt in links(soup, url):
                        year_path = re.sub(r'/\d+$', '', urlsplit(start).path)
                        if (a.find_parent(class_=re.compile('pager|pagination')) or 'next' in a.get('rel', [])) and urlsplit(nxt).netloc == urlsplit(start).netloc and (urlsplit(nxt).path == urlsplit(start).path or re.fullmatch(re.escape(year_path) + r'/\d+', urlsplit(nxt).path)):
                            if nxt not in visited:
                                queue.append(nxt)
                except Exception as exc:
                    self.error(url, exc)

    def export(self):
        fields = ['anio', 'titulo', 'url', 'numero_decreto', 'fecha_emision', 'materia', 'submateria', 'rama_derecho', 'resumen', 'diario_oficial', 'tomo', 'fecha_publicacion', 'documentos', 'archivos', 'campos_originales', 'capturado']
        with (self.out / 'decretos.csv').open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields, delimiter=';', extrasaction='ignore')
            writer.writeheader()
            for url, year, title, payload, captured in self.db.execute('SELECT * FROM decretos ORDER BY anio DESC, url'):
                data = json.loads(payload)
                for k, v in list(data.items()):
                    if isinstance(v, (dict, list)):
                        data[k] = json.dumps(v, ensure_ascii=False)
                    elif isinstance(v, str) and v.startswith(('=', '+', '-', '@')):
                        data[k] = "'" + v
                safe_title = "'" + title if title.startswith(('=', '+', '-', '@')) else title
                writer.writerow(dict(data, anio=year, titulo=safe_title, url=url, capturado=captured))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--anio', type=int, action='append', help='Repetible; omitir para todos los años detectados')
    p.add_argument('--limite', type=int, default=0, help='Limitar fichas para una prueba')
    p.add_argument('--descargar', action='store_true')
    p.add_argument('--actualizar', action='store_true', help='Volver a consultar fichas guardadas')
    p.add_argument('--salida', default='base_decretos')
    p.add_argument('--pausa', type=float, default=1)
    p.add_argument('--max-paginas', type=int, default=500)
    args = p.parse_args()
    Path(args.salida).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), logging.FileHandler(Path(args.salida)/'ejecucion.log', encoding='utf-8')])
    c = Collector(args)
    try:
        c.run()
    except Exception as exc:
        c.error(BASE, exc)
    finally:
        c.export()
        c.db.close()
    print(f'Finalizado con {c.errors} incidencias. Revise ejecucion.log. No acredita cobertura total ni vigencia jurídica.')
    return 1 if c.errors else 0

if __name__ == '__main__':
    raise SystemExit(main())
