import os
from io import BytesIO
from datetime import datetime
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib.colors import black

# Conversor de mm a puntos de ReportLab (Origen abajo-izquierda)
def get_pdf_coords(x_mm: float, y_mm: float, page_height_mm: float) -> tuple:
    # 1 mm = 72 / 25.4 = 2.83464567 puntos
    pts_per_mm = 2.83464567
    x_pts = x_mm * pts_per_mm
    y_pts = (page_height_mm - y_mm) * pts_per_mm
    return x_pts, y_pts

class PdfService:
    @staticmethod
    def generate_fua_pdf(fua_data: dict) -> bytes:
        """
        Genera el PDF del FUA (220mm x 340mm, Portrait) usando coordenadas absolutas.
        Calza exactamente sobre el formato preimpreso físico de la NTS.
        """
        buffer = BytesIO()
        # Tamaño de página personalizado FUA: 220mm x 340mm
        width_pts = 220 * mm
        height_pts = 340 * mm
        
        c = canvas.Canvas(buffer, pagesize=(width_pts, height_pts))
        c.setFont("Helvetica", 10)
        c.setFillColor(black)
        
        # Helper interno para escribir en mm (origen top-left)
        def draw_text(x_mm, y_mm, text, font_size=10, bold=False):
            font = "Helvetica-Bold" if bold else "Helvetica"
            c.setFont(font, font_size)
            x, y = get_pdf_coords(x_mm, y_mm, 340)
            c.drawString(x, y, str(text))

        # --- REPLICACIÓN DE LOGICA YII2 (actionFua) ---
        # 1. Indicador de tipo de atención: Ambulatorio (Coordenada X=106.5, Y=53)
        draw_text(106.5, 53, "X", font_size=11, bold=True)
        
        # 2. Hoja de referencia (si existe)
        ref_nro = fua_data.get("ref_nro_hoja")
        if ref_nro:
            draw_text(111.5, 53, "X", font_size=11, bold=True) # Check Referencia
            # Datos de la IPRESS de procedencia
            ref_ipress_id = fua_data.get("ref_ipress_id", "")
            ref_ipress_name = fua_data.get("ref_ipress_nombre", "")
            
            draw_text(124.5, 55, ref_ipress_id, font_size=10)
            if ref_ipress_name:
                short_name = ref_ipress_name.split("-")[0].strip()
                draw_text(154.5, 55, short_name, font_size=10)
            draw_text(197.5, 55, ref_nro, font_size=10)

        # 3. Datos de identificación del paciente (Tipo Doc y Nro Doc)
        # Tipo doc: 1 (DNI)
        tipo_doc = fua_data.get("tipo_doc", 1)
        draw_text(16, 77, str(tipo_doc), font_size=10)
        draw_text(24, 77, fua_data.get("documento", ""), font_size=10)
        
        # Código de asegurado SIS
        draw_text(59, 77, fua_data.get("cod_asegurado", ""), font_size=10)

        # 4. Datos filiación (Apellidos y Nombres)
        draw_text(16, 89, fua_data.get("apellido_p", ""), font_size=10)
        draw_text(116, 89, fua_data.get("apellido_m", ""), font_size=10)
        draw_text(16, 101, fua_data.get("nombre", ""), font_size=10)

        c.showPage()
        c.save()
        
        buffer.seek(0)
        return buffer.getvalue()

    @staticmethod
    def generate_his_report(date_str: str, service_name: str, prof_name: str, appointments: list) -> bytes:
        """
        Genera el reporte HIS A4 Horizontal (Landscape).
        Estructura de grilla de 25 registros: 12 anverso (Página A) y 13 reverso (Página B).
        Coordenadas exactas en mm heredadas de ReportHis::his_24().
        """
        buffer = BytesIO()
        # Página A4 en horizontal
        c = canvas.Canvas(buffer, pagesize=landscape(A4))
        c.setFillColor(black)
        
        # Dimensiones de la página en mm: 297mm x 210mm
        PAGE_WIDTH = 297
        PAGE_HEIGHT = 210

        def draw_text(x_mm, y_mm, text, font_size=9, bold=False, align="left"):
            font = "Helvetica-Bold" if bold else "Helvetica"
            c.setFont(font, font_size)
            x, y = get_pdf_coords(x_mm, y_mm, PAGE_HEIGHT)
            if align == "center":
                c.drawCentredString(x, y, str(text))
            else:
                c.drawString(x, y, str(text))

        # Altura incremental por fila de la grilla (basado en ReportHis switch case)
        row_y_offsets = [
            25,    # Header offset
            25,    # fila 1: y += 25
            19,    # fila 2: y += 19
            18.8,  # fila 3: y += 18.8
            18.7,  # fila 4: y += 18.7
            18.7,  # fila 5
            19,    # fila 6
            18.8,  # fila 7
            18.7,  # fila 8
            19,    # fila 9
            19,    # fila 10
            19,    # fila 11
            19,    # fila 12
            # --- Página B (Reverso) ---
            24,    # fila 13: y = 24 (Cabecera nueva)
            19.3,  # fila 14
            20,    # fila 15
            20,    # fila 16
            20,    # fila 17
            20,    # fila 18
            20,    # fila 19
            19,    # fila 20
            20,    # fila 21
            20,    # fila 22
            20,    # fila 23
            19,    # fila 24
            20     # fila 25
        ]

        def draw_his_header(page_num, row_sample):
            # Dibujar la cabecera dinámica de la hoja HIS (Fila superior)
            draw_text(20, 12, "HOSPITAL QUILLABAMBA - REGISTRO HIS DIARIO", font_size=11, bold=True)
            draw_text(20, 18, f"Especialidad: {service_name}", font_size=9)
            draw_text(120, 18, f"Médico: {prof_name}", font_size=9)
            draw_text(220, 18, f"Fecha: {date_str}   Página: {page_num}", font_size=9)
            
            # Línea divisoria
            c.setLineWidth(1)
            x_left, y_line = get_pdf_coords(15, 21, PAGE_HEIGHT)
            x_right, _ = get_pdf_coords(282, 21, PAGE_HEIGHT)
            c.line(x_left, y_line, x_right, y_line)

        # Dividir citas por páginas de 25
        chunk_size = 25
        for page_idx in range(0, len(appointments), chunk_size):
            page_appointments = appointments[page_idx : page_idx + chunk_size]
            
            # Página A (Anverso: 12 filas)
            draw_his_header(page_idx // chunk_size + 1, page_appointments[0])
            
            current_y = 21 # Y inicial
            
            for i, appt in enumerate(page_appointments):
                # i va de 0 a 24
                # Fila 1 a 12 en anverso, fila 13 a 25 en reverso
                
                # Crear página B si cruzamos el registro 12 (i = 12 es el registro 13)
                if i == 12:
                    c.showPage()
                    draw_his_header(page_idx // chunk_size + 2, appt)
                    current_y = 21 # Reiniciar Y para el reverso
                
                offset_idx = i + 1
                current_y += row_y_offsets[offset_idx]
                
                # Coordenada X base para dibujar el registro
                x = 20
                
                # Extraer datos de la cita
                pat = appt.get("patient_name", "N/A")
                dni = appt.get("dni", "N/A")
                age = appt.get("age", "")
                gender = appt.get("gender", "M")
                day = appt.get("day", "")
                
                # Dibujar Nombres y Apellidos (X = x + 25 = 45)
                draw_text(x + 25, current_y, pat, font_size=8)
                
                # Dibujar DNI (Y incrementa por el diseño preimpreso)
                # DNI 1
                draw_text(x, current_y + 3, dni, font_size=9, align="center")
                # DNI 2
                draw_text(x, current_y + 7, dni, font_size=9, align="center")
                
                # Dibujar Edad (X = x + 42 = 62)
                draw_text(x + 42, current_y + 7, str(age), font_size=9, align="center")
                
                # Dibujar Día de atención
                draw_text(x - 6, current_y + 7, str(day), font_size=9)

                # Dibujar Género (M en Y-4, F en Y+4)
                if gender == 'M':
                    draw_text(x + 56, current_y + 3, "X", font_size=10, bold=True, align="center")
                else:
                    draw_text(x + 56, current_y + 11, "X", font_size=10, bold=True, align="center")

            c.showPage()
            
        c.save()
        buffer.seek(0)
        return buffer.getvalue()
