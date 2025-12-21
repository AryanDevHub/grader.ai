import os
import json
import re
import shutil
import traceback
import time
import platform
from PIL import Image
from pdf2image import convert_from_path
import google.generativeai as genai

# Safe Load for Dotenv (Fixes the ModuleNotFoundError on Railway)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # If the module is missing, we assume we are on Railway 
    # where environment variables are already set in the dashboard.
    pass

# --- PDF Generation Imports ---
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph, Spacer, SimpleDocTemplate, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT

# --- Configuration ---
API_KEY = os.getenv('GEMINI_API_KEY')
if not API_KEY:
    print("❌ ERROR: GEMINI_API_KEY is missing from environment variables!")

if API_KEY:
    genai.configure(api_key=API_KEY)
    # Using 1.5 Flash for speed and high context window (handles multi-page scripts)
    GEMINI_MODEL = genai.GenerativeModel("gemini-1.5-flash") 

# Safety Settings: Prevents AI from blocking educational content
SAFETY_SETTINGS = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

def natural_sort_key(s):
    """Helper to sort question numbers like 1, 2, 2a, 10 correctly."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', str(s))]

def create_directory_if_not_exists(path):
    os.makedirs(path, exist_ok=True)

def process_document_to_images(file_path, output_folder):
    """Converts PDF or Image files into a list of image paths for the AI."""
    create_directory_if_not_exists(output_folder)
    
    # --- CROSS-PLATFORM POPPLER SUPPORT ---
    if platform.system() == "Windows":
        # Local Windows Path
        POPPLER_PATH = r"C:\Program Files\poppler-25.12.0\Library\bin"
    else:
        # Linux (Railway/Docker) - Poppler is installed in system path
        POPPLER_PATH = None

    ext = os.path.splitext(file_path)[1].lower()
    
    if ext == '.pdf':
        print(f" 📄 Converting PDF to images...")
        try:
            images = convert_from_path(file_path, dpi=300, poppler_path=POPPLER_PATH)
            paths = []
            for i, img in enumerate(images):
                p = os.path.join(output_folder, f"page_{i+1}.png")
                img.save(p, "PNG")
                paths.append(p)
            return paths
        except Exception as e:
            print(f" ❌ PDF conversion failed: {e}")
            return []
    elif ext in ['.jpg', '.jpeg', '.png', '.webp']:
        try:
            dest = os.path.join(output_folder, "page_1.png")
            shutil.copy2(file_path, dest)
            return [dest]
        except Exception as e:
            print(f" ❌ Image copy failed: {e}")
            return []
    return []

def _strip_markdown_json(text):
    """Clean AI response to ensure it's valid JSON (removes ```json ... ```)."""
    match = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else text.strip()

# --- Part 1: Student Info ---
def extract_student_info(answer_script_page1_path):
    print("📋 Extracting student details from cover page...")
    try:
        image = Image.open(answer_script_page1_path)
        prompt = """
        Analyze this cover page. Extract: Student Name, Enrollment Number (ID), Semester, Course Name, and Date.
        Return strictly JSON:
        {"name": "...", "enrollment_number": "...", "semester": "...", "course_name": "...", "date": "..."}
        """
        response = GEMINI_MODEL.generate_content([prompt, image], safety_settings=SAFETY_SETTINGS)
        return json.loads(_strip_markdown_json(response.text))
    except:
        return {"name": "N/A", "enrollment_number": "N/A", "semester": "N/A", "course_name": "N/A", "date": "N/A"}

# --- Part 2: Question Paper ---
def extract_questions_from_paper(qp_image_paths):
    print("🔍 Analyzing question paper structure...")
    questions_data = []
    prompt = """
    Extract all questions and their maximum marks. 
    Return a STRICT JSON array:
    [{"question_number": "1", "question_text": "...", "max_marks": 10}]
    """
    for path in qp_image_paths:
        try:
            res = GEMINI_MODEL.generate_content([prompt, Image.open(path)], safety_settings=SAFETY_SETTINGS)
            questions_data.extend(json.loads(_strip_markdown_json(res.text)))
        except: pass
    
    questions_data.sort(key=lambda x: natural_sort_key(x['question_number']))
    return questions_data

# --- Part 3: Answer Extraction ---
def extract_student_answers_from_script(answer_script_image_paths, question_paper_data):
    print("✍️ Extracting handwritten answers from script...")
    if not question_paper_data: return []

    images = [Image.open(p) for p in answer_script_image_paths]
    q_list = "\n".join([f"- Q{q['question_number']}: {q['question_text']}" for q in question_paper_data])
    
    prompt = f"""
    Transcribe the student's handwritten answers for these specific questions:
    {q_list}
    
    Return a STRICT JSON array:
    [{"question_number": "1", "student_written_answer_content": "...", "attempted": true}]
    If a question is not found in the script, set attempted to false.
    """
    
    try:
        res = GEMINI_MODEL.generate_content([prompt] + images, safety_settings=SAFETY_SETTINGS)
        extracted = json.loads(_strip_markdown_json(res.text))
        
        final_results = []
        for qp in question_paper_data:
            match = next((a for a in extracted if str(a.get("question_number")) == str(qp["question_number"])), None)
            final_results.append({
                "question_number": qp["question_number"],
                "question_text": qp["question_text"],
                "total_marks": qp["max_marks"],
                "student_answer_raw": match["student_written_answer_content"] if match else "Not Attempted",
                "attempted": match.get("attempted", False) if match else False,
                "evaluation": {"assigned_marks": 0, "mistakes": [], "feedback": ""}
            })
        return final_results
    except Exception as e:
        print(f"❌ Answer extraction failed: {e}")
        return []

# --- Part 4: Grading ---
def evaluate_answer(question_data):
    """Individual grading logic per question."""
    if not question_data["attempted"]: return question_data
    
    prompt = f"""
    Evaluate the following answer based on the question and max marks.
    Question: {question_data['question_text']}
    Max Marks: {question_data['total_marks']}
    Student Answer: {question_data['student_answer_raw']}
    
    Return JSON: {"mistakes": ["..."], "feedback": "...", "assigned_marks": X}
    """
    try:
        res = GEMINI_MODEL.generate_content(prompt, safety_settings=SAFETY_SETTINGS)
        question_data["evaluation"] = json.loads(_strip_markdown_json(res.text))
    except: pass
    return question_data

# --- Part 5: PDF Generation ---
def generate_evaluated_pdf(evaluated_answers, student_info, output_pdf_path):
    print("📄 Generating Professional Evaluation Report...")
    try:
        create_directory_if_not_exists(os.path.dirname(output_pdf_path))
        doc = SimpleDocTemplate(output_pdf_path, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []

        # Title
        title_style = ParagraphStyle('Title', parent=styles['h1'], alignment=TA_CENTER, spaceAfter=20, textColor=colors.darkblue)
        story.append(Paragraph("AI Answer Script Evaluation Report", title_style))

        # Student Details Table
        s_data = [
            ["Student Name:", student_info.get('name', 'N/A'), "Enrollment No:", student_info.get('enrollment_number', 'N/A')],
            ["Course:", student_info.get('course_name', 'N/A'), "Semester:", student_info.get('semester', 'N/A')],
            ["Evaluation Date:", time.strftime("%d-%m-%Y"), "Status:", "Evaluated"]
        ]
        t = Table(s_data, colWidths=[100, 180, 100, 180])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.aliceblue),
            ('GRID', (0, 0), (-1, -1), 1, colors.grey),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
            ('PADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)
        story.append(Spacer(1, 25))

        # Total Score Summary
        total_obs = sum(float(ans['evaluation'].get('assigned_marks', 0)) for ans in evaluated_answers)
        total_max = sum(int(ans['total_marks']) for ans in evaluated_answers)
        score_text = f"TOTAL SCORE: {total_obs} / {total_max}"
        story.append(Paragraph(score_text, styles['h2']))
        story.append(Spacer(1, 15))

        # Question Details
        for ans in evaluated_answers:
            q_header = ParagraphStyle('QH', parent=styles['h4'], backColor=colors.lightgrey, borderPadding=5)
            story.append(Paragraph(f"Q{ans['question_number']}: {ans['question_text']} (Max: {ans['total_marks']})", q_header))
            
            status_color = "green" if ans['attempted'] else "red"
            status_text = "Attempted" if ans['attempted'] else "Not Attempted"
            
            story.append(Spacer(1, 8))
            story.append(Paragraph(f"<b>Status:</b> <font color='{status_color}'>{status_text}</font> | <b>Marks Awarded:</b> {ans['evaluation'].get('assigned_marks', 0)}", styles['Normal']))
            story.append(Paragraph(f"<b>Transcription:</b> {ans['student_answer_raw']}", styles['Normal']))
            
            if ans['attempted']:
                story.append(Paragraph(f"<b>AI Feedback:</b> {ans['evaluation'].get('feedback', 'N/A')}", styles['Normal']))
            
            story.append(Spacer(1, 15))

        doc.build(story)
        print(f"✅ Report saved: {output_pdf_path}")
    except Exception as e:
        print(f"❌ PDF Creation Error: {e}")

# --- MAIN ORCHESTRATION PIPELINE ---
def main_evaluation_pipeline(answer_script_path, question_paper_path):
    """The function called by api.py to start the process."""
    run_id = int(time.time())
    ans_temp = f"temp_ans_{run_id}"
    qp_temp = f"temp_qp_{run_id}"
    
    try:
        # 1. Convert documents to images
        ans_imgs = process_document_to_images(answer_script_path, ans_temp)
        qp_imgs = process_document_to_images(question_paper_path, qp_temp)
        
        if not ans_imgs or not qp_imgs:
            print("❌ Processing failed: Missing images.")
            return

        # 2. Extract Data
        info = extract_student_info(ans_imgs[0])
        questions = extract_questions_from_paper(qp_imgs)
        
        # 3. Grade Answers
        evaluated_data = extract_student_answers_from_script(ans_imgs, questions)
        for item in evaluated_data:
            if item["attempted"]:
                evaluate_answer(item)

        # 4. Generate Final Result
        create_directory_if_not_exists("evaluated_pdfs")
        out_path = os.path.join("evaluated_pdfs", f"evaluated_result_{run_id}.pdf")
        generate_evaluated_pdf(evaluated_data, info, out_path)
        
        print(f"🚀 Pipeline finished successfully for ID {run_id}")

    except Exception as e:
        print(f"❌ Pipeline Crash: {e}")
        traceback.print_exc()
    finally:
        # Cleanup temp images to save server space
        for d in [ans_temp, qp_temp]:
            if os.path.exists(d):
                shutil.rmtree(d)