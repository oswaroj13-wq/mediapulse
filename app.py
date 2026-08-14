import os
from flask import Flask, render_template, request, send_file, after_this_request
import yt_dlp

app = Flask(__name__)

# Usamos la carpeta /tmp que es el estándar para archivos temporales en Linux/Nube
DOWNLOAD_FOLDER = os.path.join('/tmp', 'downloads')
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/download', methods=['POST'])
def download_video():
    video_url = request.form.get('url')
    format_choice = request.form.get('format_option')
    
    if not video_url:
        return "Debes proporcionar un enlace válido", 400

    if format_choice == 'audio':
        ydl_format = 'bestaudio[ext=m4a]/bestaudio'
    elif format_choice == 'video_720':
        ydl_format = 'best[height<=720][ext=mp4]/best[ext=mp4]/best'
    else:
        ydl_format = 'best[ext=mp4]/best'

    ydl_opts = {
        'format': ydl_format,
        'outtmpl': os.path.join(DOWNLOAD_FOLDER, '%(title)s.%(ext)s'),
        'nocheckcertificate': True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)
            filename = ydl.prepare_filename(info)

        # Elimina el archivo del servidor inmediatamente después de enviarlo al usuario
        @after_this_request
        def remove_file(response):
            try:
                if os.path.exists(filename):
                    os.remove(filename)
            except Exception as e:
                print(f"Error borrando archivo temporal: {e}")
            return response

        return send_file(
            filename,
            as_attachment=True,
            download_name=os.path.basename(filename)
        )

    except Exception as e:
        return f"Error al procesar el enlace: {str(e)}", 500

if __name__ == '__main__':
    # Lee el puerto que asigna el servidor en la nube
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
