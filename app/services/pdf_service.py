import os
from io import BytesIO
from datetime import datetime, date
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

    @staticmethod
    def generate_shifts_calendar_pdf(start_date: date, end_date: date, shifts: list) -> bytes:
        """
        Genera un PDF A4 Horizontal (Landscape) con el calendario de turnos.
        Agrupa los servicios en CIRUGIAS, MEDICINAS y OTROS SERVICIOS.
        """
        buffer = BytesIO()
        PAGE_WIDTH = 297
        PAGE_HEIGHT = 210
        
        c = canvas.Canvas(buffer, pagesize=landscape(A4))
        
        # Clasificar turnos
        CIRUGIAS_KW = ["CIRUGIA", "TRAUMATOLOGIA", "UROLOGIA", "OFTALMOLOGIA", "GINECOLOGIA", "OBSTETRICIA", "ODONTOLOGIA"]
        MEDICINAS_KW = ["MEDICINA", "CARDIOLOGIA", "ENDOCRINOLOGIA", "PEDIATRIA", "NEONATOLOGIA", "PSIQUIATRIA", "NEUROLOGIA", "DERMATOLOGIA", "GASTROENTEROLOGIA"]
        
        categorized = {
            "MEDICINAS": [],
            "CIRUGIAS": [],
            "OTROS SERVICIOS": []
        }
        
        for s in shifts:
            srv_name = s.servicio.nombre.upper()
            is_cirugia = any(kw in srv_name for kw in CIRUGIAS_KW)
            is_medicina = any(kw in srv_name for kw in MEDICINAS_KW)
            if is_cirugia:
                categorized["CIRUGIAS"].append(s)
            elif is_medicina:
                categorized["MEDICINAS"].append(s)
            else:
                categorized["OTROS SERVICIOS"].append(s)
                
        # Helper de dibujo de coordenadas
        def draw_text(x_mm, y_mm, text, font_size=9, bold=False, align="left", color=None):
            font = "Helvetica-Bold" if bold else "Helvetica"
            c.setFont(font, font_size)
            if color:
                c.setFillColor(color)
            else:
                c.setFillColor(black)
            x, y = get_pdf_coords(x_mm, y_mm, PAGE_HEIGHT)
            if align == "center":
                c.drawCentredString(x, y, str(text))
            elif align == "right":
                c.drawRightString(x, y, str(text))
            else:
                c.drawString(x, y, str(text))

        def draw_bar(x_mm, y_mm, width_mm, height_mm, r=0.1, g=0.2, b=0.4):
            x, y = get_pdf_coords(x_mm, y_mm + height_mm, PAGE_HEIGHT)
            c.setFillColorRGB(r, g, b)
            c.rect(x, y, width_mm * 2.83464567, height_mm * 2.83464567, fill=True, stroke=False)
            c.setFillColor(black)

        def draw_border_rect(x_mm, y_mm, width_mm, height_mm, r=0.8, g=0.8, b=0.8):
            x, y = get_pdf_coords(x_mm, y_mm + height_mm, PAGE_HEIGHT)
            c.setStrokeColorRGB(r, g, b)
            c.setLineWidth(0.5)
            c.rect(x, y, width_mm * 2.83464567, height_mm * 2.83464567, fill=False, stroke=True)

        def draw_grid_line(x1_mm, y1_mm, x2_mm, y2_mm, r=0.8, g=0.8, b=0.8):
            x1, y1 = get_pdf_coords(x1_mm, y1_mm, PAGE_HEIGHT)
            x2, y2 = get_pdf_coords(x2_mm, y2_mm, PAGE_HEIGHT)
            c.setStrokeColorRGB(r, g, b)
            c.setLineWidth(0.5)
            c.line(x1, y1, x2, y2)

        def draw_header(page_num):
            # Título principal
            draw_text(15, 12, "HOSPITAL QUILLABAMBA - PROGRAMACIÓN DIARIA DE TURNOS", font_size=12, bold=True, color=black)
            draw_text(15, 18, f"Periodo de Programación: Lunes {start_date.strftime('%Y-%m-%d')} al Sábado {end_date.strftime('%Y-%m-%d')}", font_size=9, bold=False, color=black)
            
            # Fecha e impresión
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            draw_text(282, 12, f"Generado: {now_str}", font_size=8, bold=False, align="right")
            draw_text(282, 18, f"Página: {page_num}", font_size=8, bold=False, align="right")
            
            # Línea divisoria
            draw_grid_line(15, 21, 282, 21, r=0.5, g=0.5, b=0.5)

        def draw_table_headers(y_mm):
            # Fondo del header de la tabla
            draw_bar(15, y_mm, 267, 7, r=0.2, g=0.3, b=0.5)
            # Textos en blanco
            from reportlab.lib.colors import white
            draw_text(17, y_mm + 5, "Especialidad", font_size=9, bold=True, color=white)
            draw_text(72, y_mm + 5, "Médico Profesional", font_size=9, bold=True, color=white)
            draw_text(147, y_mm + 5, "Fecha / Día de Semana", font_size=9, bold=True, color=white)
            draw_text(197, y_mm + 5, "Turno", font_size=9, bold=True, color=white)
            draw_text(227, y_mm + 5, "Horario", font_size=9, bold=True, color=white)
            draw_text(257, y_mm + 5, "Cupos Ofertados", font_size=9, bold=True, color=white)

        # Iniciar variables de control de página
        page_num = 1
        draw_header(page_num)
        y = 25  # Posición Y actual en mm

        categories_to_draw = [
            ("I. ESPECIALIDADES DE MEDICINA (MEDICINAS)", "MEDICINAS"),
            ("II. ESPECIALIDADES DE CIRUGÍA (CIRUGÍAS)", "CIRUGIAS"),
            ("III. OTRAS ESPECIALIDADES Y SERVICIOS", "OTROS SERVICIOS")
        ]

        # Mapeo de día de semana en español
        dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

        for title, key in categories_to_draw:
            group_shifts = categorized[key]
            
            # Verificar si hay espacio para el título de categoría y el header de la tabla
            # Título de categoría (8mm) + Header de tabla (7mm) + al menos 1 fila (6mm) = 21mm
            if y + 21 > 195:
                c.showPage()
                page_num += 1
                draw_header(page_num)
                y = 25
                
            # Dibujar Título de la Categoría
            draw_bar(15, y, 267, 6, r=0.1, g=0.15, b=0.25)
            from reportlab.lib.colors import white
            draw_text(17, y + 4.5, title, font_size=9, bold=True, color=white)
            y += 6.5
            
            # Dibujar Cabeceras de Tabla
            draw_table_headers(y)
            y += 7
            
            if not group_shifts:
                draw_border_rect(15, y, 267, 7)
                draw_text(20, y + 5, "No se registran programaciones médicas para esta categoría en las fechas indicadas.", font_size=8, bold=False, color=black)
                y += 7.5
                continue
                
            # Dibujar cada turno del grupo
            for s in group_shifts:
                # Si se pasa del límite vertical, saltar página
                if y + 7 > 195:
                    c.showPage()
                    page_num += 1
                    draw_header(page_num)
                    y = 25
                    # Volver a dibujar cabeceras de la tabla actual
                    draw_table_headers(y)
                    y += 7
                    
                # Dibujar celdas
                draw_border_rect(15, y, 267, 6)
                
                # Nombre especialidad
                srv_str = f"[{s.servicio.codigo_ups}] {s.servicio.nombre}"
                if len(srv_str) > 30:
                    srv_str = srv_str[:28] + "..."
                draw_text(17, y + 4, srv_str, font_size=8, bold=True)
                
                # Médico
                med_str = s.profesional.full_name
                if len(med_str) > 35:
                    med_str = med_str[:33] + "..."
                draw_text(72, y + 4, med_str, font_size=8)
                
                # Fecha / Día
                weekday_name = dias_semana[s.fecha.weekday()]
                date_str = f"{s.fecha.strftime('%Y-%m-%d')} ({weekday_name})"
                draw_text(147, y + 4, date_str, font_size=8)
                
                # Turno
                draw_text(197, y + 4, s.turno, font_size=8)
                
                # Horario
                time_str = f"{s.hora_inicio.strftime('%H:%M')} - {s.hora_fin.strftime('%H:%M')}"
                draw_text(227, y + 4, time_str, font_size=8)
                
                # Cupos
                draw_text(270, y + 4, str(s.cupos_totales), font_size=8, align="center")
                
                y += 6
                
            y += 3  # Separación entre categorías

        c.showPage()
        c.save()
        buffer.seek(0)
        return buffer.getvalue()
