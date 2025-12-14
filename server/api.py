from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
import os
import shutil
from typing import Optional, Dict
from project import main_evaluation_pipeline
import uuid
import asyncio
import queue
import threading
import sys
from io import StringIO
import time

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("storage", exist_ok=True)
os.makedirs("evaluated_pdfs", exist_ok=True)

evaluation_logs: Dict[str, queue.Queue] = {}

class LogCapture:
    def __init__(self, evaluation_id: str):
        self.evaluation_id = evaluation_id
        self.queue = queue.Queue()
        evaluation_logs[evaluation_id] = self.queue
        self.original_stdout = sys.stdout
        self.string_io = StringIO()

    def write(self, message):
        self.original_stdout.write(message)
        self.string_io.write(message)
        self.queue.put(message)

    def flush(self):
        self.original_stdout.flush()
        self.string_io.flush()

    def close(self):
        sys.stdout = self.original_stdout
        self.queue.put(None)
        if self.evaluation_id in evaluation_logs:
            del evaluation_logs[self.evaluation_id]

def run_evaluation(evaluation_id: str, answer_script_path: str, question_paper_path: str):
    try:
        log_capture = LogCapture(evaluation_id)
        sys.stdout = log_capture

        main_evaluation_pipeline(answer_script_path, question_paper_path)

        evaluated_pdfs = os.listdir("evaluated_pdfs")
        if evaluated_pdfs:
            latest_pdf = max(
                [os.path.join("evaluated_pdfs", f) for f in evaluated_pdfs],
                key=os.path.getctime
            )
            new_pdf_path = f"evaluated_pdfs/evaluated_{evaluation_id}.pdf"
            if os.path.exists(new_pdf_path):
                 os.remove(new_pdf_path)
            os.rename(latest_pdf, new_pdf_path)
    except Exception as e:
        print(f"Error during evaluation: {str(e)}")
    finally:
        log_capture.close()

@app.post("/upload-pdfs/")
async def upload_pdfs(
    background_tasks: BackgroundTasks,
    answer_script: UploadFile = File(...),
    question_paper: UploadFile = File(...)
):
    try:
        evaluation_id = str(uuid.uuid4())
        
        # --- FIX: DETECT EXTENSION CORRECTLY ---
        ans_filename = answer_script.filename.lower()
        if ans_filename.endswith(('.jpg', '.jpeg', '.png')):
            ans_ext = os.path.splitext(ans_filename)[1]
        else:
            ans_ext = ".pdf"
            
        qp_filename = question_paper.filename.lower()
        if qp_filename.endswith(('.jpg', '.jpeg', '.png')):
            qp_ext = os.path.splitext(qp_filename)[1]
        else:
            qp_ext = ".pdf"

        # Save files with correct extension
        answer_script_path = f"storage/answer_script_{evaluation_id}{ans_ext}"
        question_paper_path = f"storage/question_paper_{evaluation_id}{qp_ext}"
        
        with open(answer_script_path, "wb") as buffer:
            shutil.copyfileobj(answer_script.file, buffer)
        
        with open(question_paper_path, "wb") as buffer:
            shutil.copyfileobj(question_paper.file, buffer)
        
        background_tasks.add_task(
            run_evaluation,
            evaluation_id,
            answer_script_path,
            question_paper_path
        )
        
        return {
            "status": "processing",
            "message": "Evaluation started",
            "evaluation_id": evaluation_id
        }
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

@app.get("/get-evaluated-pdf/{evaluation_id}")
async def get_evaluated_pdf(evaluation_id: str):
    pdf_path = f"evaluated_pdfs/evaluated_{evaluation_id}.pdf"
    
    if not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="Evaluated PDF not found.")
    
    return FileResponse(pdf_path, media_type="application/pdf", filename=f"evaluated_script_{evaluation_id}.pdf")

@app.get("/evaluation-logs/{evaluation_id}")
async def get_evaluation_logs(evaluation_id: str):
    if evaluation_id not in evaluation_logs:
        raise HTTPException(status_code=404, detail="Evaluation not found")

    async def event_generator():
        log_queue = evaluation_logs[evaluation_id]
        while True:
            try:
                message = log_queue.get(timeout=1)
                if message is None: break
                yield f"data: {message}\n\n"
            except queue.Empty:
                yield "data: \n\n"
                await asyncio.sleep(0.1)
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)