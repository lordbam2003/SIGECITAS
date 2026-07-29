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
    def generate_his_report(date_str: str, service_name: str, prof_name: str, prof_dni: str, ups_code: str, turno: str, appointments: list) -> bytes:
        """
        Genera el PDF del HIS preimpreso cargando los templates his_a.pdf (anverso) e his_b.pdf (reverso),
        e imprimiendo los valores en las posiciones exactas heredadas de Yii2.
        """
        import os
        from pypdf import PdfReader, PdfWriter
        import io
        
        static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
        his_a_path = os.path.join(static_dir, "his_a.pdf")
        his_b_path = os.path.join(static_dir, "his_b.pdf")
        
        if not os.path.exists(his_a_path) or not os.path.exists(his_b_path):
            raise FileNotFoundError("Los archivos de plantilla his_a.pdf o his_b.pdf no existen en static.")
            
        # Parsear fecha
        try:
            val_date = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            val_date = datetime.now()
            
        year_two_digits = val_date.strftime("%y")
        month_two_digits = val_date.strftime("%m")
        day_str = val_date.strftime("%d")
        
        PAGE_WIDTH = 210
        PAGE_HEIGHT = 297
        
        # Helper to draw a single canvas page
        def create_canvas_page(page_type: str, page_appts: list) -> bytes:
            buf = BytesIO()
            c = canvas.Canvas(buf, pagesize=A4)
            c.setFillColor(black)
            
            def draw_text(x_mm, y_mm, text, font_size=9, bold=False, align="left"):
                font = "Helvetica-Bold" if bold else "Helvetica"
                c.setFont(font, font_size)
                x, y = get_pdf_coords(x_mm, y_mm, PAGE_HEIGHT)
                if align == "center":
                    c.drawCentredString(x, y, str(text))
                elif align == "right":
                    c.drawRightString(x, y, str(text))
                else:
                    c.drawString(x, y, str(text))
                    
            if page_type == "A":
                # Cabecera A (Anverso)
                # addheader
                draw_text(18, 30, year_two_digits, font_size=10)
                draw_text(35, 30, month_two_digits, font_size=10)
                draw_text(106, 30, ups_code, font_size=10)
                draw_text(135, 30, f"{service_name} - {turno}", font_size=10)
                draw_text(85.5, 37, prof_name, font_size=10)
                draw_text(180, 37, prof_dni, font_size=10)
                
                # header_his_a
                draw_text(25, 37, month_two_digits, font_size=8)
                draw_text(97, 37, ups_code, font_size=8)
                draw_text(169, 37, prof_dni, font_size=8)
                
                # Filas 1 a 12
                y = 25
                x = 20
                
                row_y_offsets = {
                    1: 25, 2: 19, 3: 18.8, 4: 18.7, 5: 18.7,
                    6: 19, 7: 18.8, 8: 18.7, 9: 19, 10: 19,
                    11: 19, 12: 19
                }
                
                for i in range(1, 13):
                    if i - 1 < len(page_appts):
                        appt = page_appts[i - 1]
                        y += row_y_offsets[i]
                        
                        # Nombre Paciente (X = x+25 = 45, Y = y)
                        pat_name = appt.get("patient_name", "")
                        if len(pat_name) > 32:
                            pat_name = pat_name[:30] + "..."
                        draw_text(x + 25, y, pat_name, font_size=8)
                        
                        # DNI 1 (X = x = 20, Y = y+7)
                        dni = appt.get("dni", "")
                        draw_text(x, y + 7, dni, font_size=10, align="center")
                        
                        # DNI 2 (X = x = 20, Y = y+11)
                        draw_text(x, y + 11, dni, font_size=10, align="center")
                        
                        # Edad (X = x+42 = 62, Y = y+11)
                        draw_text(x + 42, y + 11, str(appt.get("age", "")), font_size=10, align="center")
                        
                        # Día de atención (X = 14, Y = y+11)
                        appt_day = appt.get("day", day_str)
                        draw_text(14, y + 11, str(appt_day), font_size=10)
                        
                        # Género M/F (X = 76, Y = y+7 para M, Y = y+15 para F)
                        gender = appt.get("gender", "M")
                        if gender == "M":
                            draw_text(76, y + 7, "X", font_size=14, align="center")
                        else:
                            draw_text(76, y + 15, "X", font_size=14, align="center")
                            
            else: # page_type == "B"
                # Cabecera B (Reverso)
                # header_his_b
                draw_text(25, 10, month_two_digits, font_size=8)
                draw_text(98, 10, ups_code, font_size=8)
                draw_text(164, 10, prof_dni, font_size=8)
                
                # Filas 13 a 25
                y = 24
                x = 20
                
                row_y_offsets = {
                    13: 0, 14: 19.3, 15: 20, 16: 20, 17: 20,
                    18: 20, 19: 20, 20: 19, 21: 20, 22: 20,
                    23: 20, 24: 19, 25: 20
                }
                
                for i in range(13, 26):
                    if i - 1 < len(page_appts):
                        appt = page_appts[i - 1]
                        y += row_y_offsets[i]
                        
                        # Nombre Paciente (X = x+25 = 45, Y = y)
                        pat_name = appt.get("patient_name", "")
                        if len(pat_name) > 32:
                            pat_name = pat_name[:30] + "..."
                        draw_text(x + 25, y, pat_name, font_size=8)
                        
                        # DNI 1 (X = x = 20, Y = y+7)
                        dni = appt.get("dni", "")
                        draw_text(x, y + 7, dni, font_size=10, align="center")
                        
                        # DNI 2 (X = x = 20, Y = y+11)
                        draw_text(x, y + 11, dni, font_size=10, align="center")
                        
                        # Edad (X = x+42 = 62, Y = y+11)
                        draw_text(x + 42, y + 11, str(appt.get("age", "")), font_size=10, align="center")
                        
                        # Día de atención (X = 16, Y = y+11)
                        appt_day = appt.get("day", day_str)
                        draw_text(16, y + 11, str(appt_day), font_size=10)
                        
                        # Género M/F (X = 76, Y = y+7 para M, Y = y+15 para F)
                        gender = appt.get("gender", "M")
                        if gender == "M":
                            draw_text(76, y + 7, "X", font_size=14, align="center")
                        else:
                            draw_text(76, y + 15, "X", font_size=14, align="center")
                            
            c.showPage()
            c.save()
            buf.seek(0)
            return buf.getvalue()

        # Separar citas por bloques de 25
        chunk_size = 25
        writer = PdfWriter()
        
        for chunk_idx in range(0, len(appointments), chunk_size):
            chunk = appointments[chunk_idx : chunk_idx + chunk_size]
            
            # Anverso A (registros 1 a 12 del bloque)
            chunk_a = chunk[0:12]
            canvas_a = create_canvas_page("A", chunk_a)
            
            template_pdf_a = PdfReader(his_a_path)
            template_page_a = template_pdf_a.pages[0]
            
            canvas_pdf_a = PdfReader(io.BytesIO(canvas_a))
            canvas_page_a = canvas_pdf_a.pages[0]
            
            template_page_a.merge_page(canvas_page_a)
            writer.add_page(template_page_a)
            
            # Reverso B (registros 13 a 25 del bloque)
            if len(chunk) > 12:
                chunk_b = chunk[12:25]
                canvas_b = create_canvas_page("B", chunk_b)
                
                template_pdf_b = PdfReader(his_b_path)
                template_page_b = template_pdf_b.pages[0]
                
                canvas_pdf_b = PdfReader(io.BytesIO(canvas_b))
                canvas_page_b = canvas_pdf_b.pages[0]
                
                template_page_b.merge_page(canvas_page_b)
                writer.add_page(template_page_b)
                
        output_bytes = io.BytesIO()
        writer.write(output_bytes)
        return output_bytes.getvalue()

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

    @staticmethod
    def generate_pending_histories_pdf(date_str: str, appointments: list) -> bytes:
        """
        Genera un PDF A4 Vertical con la lista de historias clínicas físicas pendientes de entregar a consultorio.
        """
        buffer = BytesIO()
        PAGE_WIDTH = 210
        PAGE_HEIGHT = 297
        
        c = canvas.Canvas(buffer, pagesize=A4)
        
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

        def draw_grid_line(x1_mm, y1_mm, x2_mm, y2_mm, r=0.8, g=0.8, b=0.8):
            x1, y1 = get_pdf_coords(x1_mm, y1_mm, PAGE_HEIGHT)
            x2, y2 = get_pdf_coords(x2_mm, y2_mm, PAGE_HEIGHT)
            c.setStrokeColorRGB(r, g, b)
            c.setLineWidth(0.5)
            c.line(x1, y1, x2, y2)

        def draw_header(page_num, total_pages):
            # Banner superior
            x, y = get_pdf_coords(15, 12 + 15, PAGE_HEIGHT)
            c.setFillColorRGB(0.078, 0.443, 0.384) # Teal Hospital
            c.rect(x, y, 180 * 2.83464567, 15 * 2.83464567, fill=True, stroke=False)
            
            # Texto blanco en banner
            c.setFont("Helvetica-Bold", 11)
            c.setFillColorRGB(1, 1, 1)
            x_txt, y_txt = get_pdf_coords(20, 21, PAGE_HEIGHT)
            c.drawString(x_txt, y_txt, "HISTORIAS CLINICAS PENDIENTES DE ENTREGA A CONSULTORIO")
            
            # Bloque de información
            c.setFillColor(black)
            draw_text(15, 35, f"Fecha de Citas: {date_str}", font_size=10, bold=True)
            draw_text(15, 40, f"Generado el: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", font_size=9)
            draw_text(150, 35, f"Total Pendientes: {len(appointments)}", font_size=10, bold=True, align="right")
            draw_text(195, 40, f"Pagina: {page_num} de {total_pages}", font_size=9, align="right")
            
            # Cabecera de Tabla
            y_table_hdr = 48
            x_th, y_th = get_pdf_coords(15, y_table_hdr + 8, PAGE_HEIGHT)
            c.setFillColorRGB(0.9, 0.9, 0.9)
            c.rect(x_th, y_th, 180 * 2.83464567, 8 * 2.83464567, fill=True, stroke=False)
            
            # Etiquetas
            c.setFillColor(black)
            draw_text(20, y_table_hdr + 5.5, "CUPO / HORA", font_size=8, bold=True)
            draw_text(45, y_table_hdr + 5.5, "N° HISTORIA", font_size=8, bold=True)
            draw_text(70, y_table_hdr + 5.5, "PACIENTE (DNI)", font_size=8, bold=True)
            draw_text(125, y_table_hdr + 5.5, "SERVICIO / ESPECIALIDAD", font_size=8, bold=True)
            draw_text(165, y_table_hdr + 5.5, "MEDICO CONSULTORIO", font_size=8, bold=True)
            
            # Línea divisoria
            draw_grid_line(15, y_table_hdr + 8, 195, y_table_hdr + 8, r=0.5, g=0.5, b=0.5)

        chunk_size = 25
        total_pages = max(1, (len(appointments) + chunk_size - 1) // chunk_size)
        
        for page_idx in range(0, len(appointments), chunk_size):
            page_num = (page_idx // chunk_size) + 1
            page_appts = appointments[page_idx : page_idx + chunk_size]
            
            draw_header(page_num, total_pages)
            
            current_y = 56 # Y inicial para filas de la tabla
            row_height = 8
            
            for idx, appt in enumerate(page_appts):
                # Fondo alterno
                if idx % 2 == 1:
                    x_r, y_r = get_pdf_coords(15, current_y + row_height, PAGE_HEIGHT)
                    c.setFillColorRGB(0.97, 0.97, 0.97)
                    c.rect(x_r, y_r, 180 * 2.83464567, row_height * 2.83464567, fill=True, stroke=False)
                
                c.setFillColor(black)
                
                # Datos formateados
                cupo_hora = f"Cupo {appt.get('numero_cupo')} - {appt.get('hora')}"
                hcl = appt.get("hcl", "N/A")
                paciente = f"{appt.get('patient_name')} ({appt.get('dni')})"
                servicio = appt.get("service_name", "N/A")
                medico = appt.get("professional_name", "N/A")
                
                # Truncar cadenas
                if len(paciente) > 30:
                    paciente = paciente[:27] + "..."
                if len(servicio) > 22:
                    servicio = servicio[:19] + "..."
                if len(medico) > 22:
                    medico = medico[:19] + "..."
                
                draw_text(20, current_y + 5, cupo_hora, font_size=8)
                draw_text(45, current_y + 5, hcl, font_size=8, bold=True)
                draw_text(70, current_y + 5, paciente, font_size=8)
                draw_text(125, current_y + 5, servicio, font_size=8)
                draw_text(165, current_y + 5, medico, font_size=8)
                
                # Línea inferior de la fila
                draw_grid_line(15, current_y + row_height, 195, current_y + row_height, r=0.85, g=0.85, b=0.85)
                
                current_y += row_height
                
            c.showPage()
            
        c.save()
        buffer.seek(0)
        return buffer.getvalue()
