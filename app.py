import os
import sqlite3
import base64
import json
import urllib.request
import urllib.error
from datetime import datetime
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024

# LEEMOS LA KEY DESDE LAS VARIABLES DE ENTORNO DE RENDER
GENAI_API_KEY = os.environ.get("API_KEY")

DB_NAME = "compara_precios.db"

def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS capturas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            comercio TEXT NOT NULL,
            fecha TEXT NOT NULL,
            tasa_aplicada REAL NOT NULL,
            total_productos INTEGER DEFAULT 0
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            captura_id INTEGER NOT NULL,
            nombre TEXT NOT NULL,
            precio_bs REAL,
            precio_usd REAL,
            precio_original REAL,
            moneda_original TEXT,
            FOREIGN KEY (captura_id) REFERENCES capturas (id) ON DELETE CASCADE
        )
    ''')
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/procesar', methods=['POST'])
def procesar():
    if not GENAI_API_KEY:
        return jsonify({'success': False, 'error': 'API_KEY no configurada en el servidor.'}), 500
        
    try:
        comercio = request.form.get('comercio', 'Comercio Desconocido')
        tasa = float(request.form.get('tasa', 36.50))
        archivos = request.files.getlist('fotos')
        
        if not archivos or archivos[0].filename == '':
            return jsonify({'success': False, 'error': 'No se adjuntaron fotos.'}), 400

        parts = [{"text": "Analiza estas facturas y devuelve un JSON: [{'nombre': '...', 'precio': 0.0, 'moneda': '...'}]"}]

        for file in archivos:
            b64_data = base64.b64encode(file.read()).decode('utf-8')
            parts.append({"inline_data": {"mimeType": "image/jpeg", "data": b64_data}})

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent?key={GENAI_API_KEY}"
        
        req = urllib.request.Request(
            url,
            data=json.dumps({"contents": [{"parts": parts}]}).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST'
        )

        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode('utf-8'))
            texto_respuesta = res_data['candidates'][0]['content']['parts'][0]['text'].replace("```json", "").replace("```", "").strip()
            productos_extraidos = json.loads(texto_respuesta)

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO capturas (comercio, fecha, tasa_aplicada, total_productos) VALUES (?, ?, ?, ?)",
                       (comercio, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tasa, len(productos_extraidos)))
        captura_id = cursor.lastrowid

        for prod in productos_extraidos:
            precio_orig = float(prod.get("precio", 0.0))
            moneda = str(prod.get("moneda", "BS")).upper()
            precio_usd = precio_orig if "USD" in moneda or "$" in moneda else round(precio_orig / tasa, 2)
            precio_bs = precio_orig if "BS" in moneda else round(precio_orig * tasa, 2)
            
            cursor.execute("INSERT INTO productos (captura_id, nombre, precio_bs, precio_usd, precio_original, moneda_original) VALUES (?, ?, ?, ?, ?, ?)",
                           (captura_id, prod.get("nombre"), precio_bs, precio_usd, precio_orig, moneda))
        
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'total': len(productos_extraidos)})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/comparar', methods=['GET'])
def comparar():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT p.nombre, p.precio_bs, p.precio_usd, c.comercio FROM productos p JOIN capturas c ON p.captura_id = c.id ORDER BY p.nombre ASC, p.precio_usd ASC')
        rows = cursor.fetchall()
        conn.close()

        if not rows: return jsonify({'success': False, 'mensaje': 'Sin datos.'})

        comparativa = {}
        for r in rows:
            nombre = r["nombre"].title()
            if nombre not in comparativa: comparativa[nombre] = []
            comparativa[nombre].append({"comercio": r["comercio"], "precio_bs": r["precio_bs"], "precio_usd": r["precio_usd"]})

        resultados = []
        for prod, lista in comparativa.items():
            mejor = sorted(lista, key=lambda x: x['precio_usd'])[0]
            resultados.append({"producto": prod, "mejor_comercio": mejor["comercio"], "precio_usd": mejor["precio_usd"], "precio_bs": mejor["precio_bs"], "todas_opciones": lista})

        return jsonify({'success': True, 'comparativa': resultados})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/obtener_capturas')
def obtener_capturas():
    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM capturas ORDER BY id DESC LIMIT 10").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

if __name__ == '__main__':
    # Render asignará automáticamente el puerto mediante la variable de entorno PORT
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)
