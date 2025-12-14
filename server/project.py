import os
import json
import re
import shutil
import traceback
from PIL import Image
from pdf2image import convert_from_path
from dotenv import load_dotenv
import google.generativeai as genai

# Load environment variables
load_dotenv()

# --- PDF Generation Imports (Updated for Tables & Colors) ---
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph, Spacer, SimpleDocTemplate, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT

# --- Configuration ---
API_KEY = os.getenv('GEMINI_API_KEY')
if not API_KEY:
    print("❌ ERROR: GEMINI_API_KEY is missing from .env file!")

if API_KEY:
    genai.configure(api_key=API_KEY)
    # Using 1.5 Flash for speed and reliability with JSON
    GEMINI_MODEL = genai.GenerativeModel("gemini-1.5-flash") 

# Safety Settings (Prevents "Safety" blocks on exam content)
SAFETY_SETTINGS = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

def natural_sort_key(s):
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', str(s))]

# --- Utility Functions ---
def create_directory_if_not_exists(path):
    os.makedirs(path, exist_ok=True)

def process_document_to_images(file_path, output_folder):
    create_directory_if_not_exists(output_folder)
    filename = os.path.basename(file_path)
    print(f" Processing file: {filename}...")
    
    # YOUR SPECIFIC POPPLER PATH
    POPPLER_BIN_PATH = r"C:\Program Files\poppler-25.12.0\Library\bin"

    ext = os.path.splitext(file_path)[1].lower()
    
    if ext == '.pdf':
        print(" Detected PDF. Converting to images...")
        try:
            images = convert_from_path(file_path, dpi=300, poppler_path=POPPLER_BIN_PATH)
            page_image_paths = []
            for i, img in enumerate(images):
                page_image_path = os.path.join(output_folder, f"page_{i+1}.png")
                img.save(page_image_path, "PNG")
                page_image_paths.append(page_image_path)
                print(f"  ✓ Page {i+1} processed")
            return page_image_paths
        except Exception as e:
            print(f" ❌ PDF conversion failed: {e}")
            return []
    elif ext in ['.jpg', '.jpeg', '.png', '.webp']:
        print(" Detected Image file. Using directly...")
        try:
            dest_path = os.path.join(output_folder, "page_1.png")
            shutil.copy2(file_path, dest_path)
            return [dest_path]
        except Exception as e:
            print(f" ❌ Image processing failed: {e}")
            return []
    else:
        print(f" ❌ Unsupported file format: {ext}")
        return []

def _strip_markdown_json(text):
    match = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text.strip()

# --- Part 1: Initial Processing ---
def extract_student_info(answer_script_page1_path):
    print("\n📋 Extracting student information...")
    try:
        image = Image.open(answer_script_page1_path)
        prompt = """
        Analyze this cover page. Extract Student Identity.
        Look for: Name, Enrollment Number (or Roll No/ID), Semester, Course, Date.
        If handwritten text at the top looks like a name, assume it is the Name.
        Return strictly JSON:
        {
            "name": "Found Name or N/A",
            "enrollment_number": "Found ID or N/A",
            "semester": "Found Sem or N/A",
            "course_name": "Found Course or N/A",
            "date": "Found Date or N/A"
        }
        """
        response = GEMINI_MODEL.generate_content([prompt, image], safety_settings=SAFETY_SETTINGS)
        print(f"   [DEBUG] Student Info Found: {response.text.strip()[:50]}...") 
        return json.loads(_strip_markdown_json(response.text))
    except Exception as e:
        print(f" ⚠️ Warning: Student info extraction failed: {e}")
        return {"name": "N/A", "enrollment_number": "N/A", "semester": "N/A", "course_name": "N/A", "date": "N/A"}

# --- Part 2: Question Paper Processing ---
def extract_questions_from_paper(qp_image_paths):
    print("\n Analyzing question paper...")
    questions_data = []
    
    # Updated Prompt for "Right-side Marks"
    prompt = """
    Extract questions and marks from this image.
    Marks are often written at the far right end of the line (e.g., "10" or "(10)" or "[5]").
    
    Return STRICT JSON array:
    [
      {"question_number": "1", "question_text": "Text...", "max_marks": 10},
      {"question_number": "2a", "question_text": "Text...", "max_marks": 5}
    ]
    If marks are missing, use 0.
    """

    for i, qp_path in enumerate(qp_image_paths):
        print(f"  Processing page {i+1}...")
        try:
            image = Image.open(qp_path)
            response = GEMINI_MODEL.generate_content([prompt, image], safety_settings=SAFETY_SETTINGS)
            extracted_qps = json.loads(_strip_markdown_json(response.text))
            for q in extracted_qps:
                q['max_marks'] = int(q.get('max_marks', 0))
                questions_data.append(q)
            print(f"  ✓ Extracted {len(extracted_qps)} questions")
        except Exception as e:
            print(f"  ❌ Error processing page {i+1}: {e}")

    questions_data.sort(key=lambda x: natural_sort_key(x['question_number']))
    return questions_data

# --- Part 3: Answer Extraction ---
def extract_student_answers_from_script(answer_script_image_paths, question_paper_data):
    print(f"\n Analyzing student's answer script...")
    if not question_paper_data: return []

    try:
        answer_script_images = [Image.open(p) for p in answer_script_image_paths]
        questions_list_str = "\n".join([f"- Q{q['question_number']}: {q['question_text']} (Marks: {q['max_marks']})" for q in question_paper_data])
        
        master_prompt = f"""
        Examiner Task: Extract student answers for these questions:
        {questions_list_str}
        
        Return STRICT JSON array:
        [
          {{"question_number": "1", "student_written_answer_content": "Full answer text...", "attempted": true}}
        ]
        If not attempted, set attempted: false.
        """

        content_parts = [master_prompt] + answer_script_images
        response = GEMINI_MODEL.generate_content(content_parts, safety_settings=SAFETY_SETTINGS)
        extracted_answers = json.loads(_strip_markdown_json(response.text))
        
        final_data = []
        for qp_q in question_paper_data:
            q_num = qp_q["question_number"]
            match = next((a for a in extracted_answers if a.get("question_number") == q_num), None)
            final_data.append({
                "question_number": q_num,
                "question_text": qp_q["question_text"],
                "total_marks": qp_q["max_marks"],
                "student_answer_raw": match["student_written_answer_content"] if match else "Not Attempted",
                "attempted": match.get("attempted", False) if match else False,
                "evaluation": {"assigned_marks": 0, "mistakes": [], "feedback": ""}
            })
        return final_data
    except Exception as e:
        print(f" ❌ Error analyzing script: {e}")
        return []

# --- Part 4: Evaluation ---
def evaluate_answer(question_data):
    if not question_data["attempted"]: return question_data
    prompt = f"""Evaluate answer. Question: {question_data['question_text']} Student Answer: {question_data['student_answer_raw']} Max Marks: {question_data['total_marks']} Return JSON: {{ "mistakes": ["..."], "feedback": "...", "assigned_marks": X }}"""
    try:
        response = GEMINI_MODEL.generate_content(prompt, safety_settings=SAFETY_SETTINGS)
        question_data["evaluation"] = json.loads(_strip_markdown_json(response.text))
        return question_data
    except:
        return question_data

# --- Part 5: PDF Generation (Professional Table Layout) ---
def generate_evaluated_pdf(original_qp_path, evaluated_answers, student_info, output_pdf_path):
    print("\n Generating Professional PDF report...")
    try:
        create_directory_if_not_exists(os.path.dirname(output_pdf_path))
        doc = SimpleDocTemplate(output_pdf_path, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []

        # 1. Main Title
        title_style = ParagraphStyle('Title', parent=styles['h1'], alignment=TA_CENTER, spaceAfter=20, textColor=colors.darkblue)
        story.append(Paragraph("AI Answer Script Evaluation Report", title_style))

        # 2. Student Details Table (THIS IS WHAT YOU ASKED FOR)
        student_data = [
            ["Student Name:", student_info.get('name', 'N/A'), "Enrollment No:", student_info.get('enrollment_number', 'N/A')],
            ["Course:", student_info.get('course_name', 'N/A'), "Semester:", student_info.get('semester', 'N/A')],
            ["Date:", student_info.get('date', 'N/A'), "Evaluation ID:", "Auto-Generated"]
        ]

        t = Table(student_data, colWidths=[100, 180, 100, 180])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.aliceblue),
            ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 1, colors.white),
            ('BOX', (0, 0), (-1, -1), 1, colors.grey),
        ]))
        story.append(t)
        story.append(Spacer(1, 20))

        # 3. Score Summary
        total_obtained = sum(float(ans['evaluation'].get('assigned_marks', 0)) for ans in evaluated_answers)
        total_max = sum(int(ans['total_marks']) for ans in evaluated_answers)
        percentage = (total_obtained / total_max * 100) if total_max > 0 else 0

        summary_style = ParagraphStyle('Summary', parent=styles['h2'], alignment=TA_CENTER, spaceAfter=20, textColor=colors.darkgreen)
        story.append(Paragraph(f"TOTAL SCORE: {total_obtained} / {total_max} ({percentage:.1f}%)", summary_style))
        story.append(Spacer(1, 10))

        # 4. Detailed Question Breakdown
        for ans in evaluated_answers:
            # Header for Question
            q_style = ParagraphStyle('QHeader', parent=styles['h4'], textColor=colors.black, backColor=colors.lightgrey, borderPadding=5)
            q_text = f"Q{ans['question_number']}: {ans['question_text']} (Max: {ans['total_marks']})"
            story.append(Paragraph(q_text, q_style))
            story.append(Spacer(1, 5))

            # Marks and Status
            marks = ans['evaluation'].get('assigned_marks', 0)
            status = "Attempted" if ans['attempted'] else "Not Attempted"
            status_color = "green" if ans['attempted'] else "red"