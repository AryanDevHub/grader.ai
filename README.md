Grader.ai -- OCR-Based Answer Script Evaluator 

Grader.ai is a full-stack system that automatically evaluates handwritten answer scripts against their corresponding question papers.\
It uses Google Cloud Vision OCR to extract text from scanned PDFs and provides real-time, visual feedback to students or evaluators. 

🚀 Live Demo 

Experience Grader.ai here: <https://grader-ai.vercel.app/> 

✨ Features 

-   High Accuracy OCR -- Achieves ~89 % accuracy on diverse handwritten PDFs using Google Cloud Vision. 

-   Multi-page Handling -- Splits multi-page scanned answer sheets into answer blocks and converts them to images for precise text extraction. 

-   Asynchronous Evaluation -- Leverages FastAPI background tasks to process large scripts without blocking. 

-   Real-time Progress -- Streams evaluation updates to the frontend via Server-Sent Events (SSE). 

-   Evaluated PDFs -- Generates downloadable PDFs with extracted answers and visual feedback overlays.

🛠️ Tech Stack
--------------

| Layer | Technologies |
| --- | --- |
| **Frontend** | React, TypeScript, Tailwind CSS |
| **Backend** | FastAPI (Python), SSE for real-time updates |
| **OCR** | Google Cloud Vision API |
| **PDF/Image** | pdf2image, Pillow |
| **Deployment** | Vercel (frontend), any FastAPI-compatible host |


🧩 Usage
--------

1.  Upload a scanned handwritten answer script PDF and the corresponding question paper.

2.  Start evaluation -- progress updates stream live.

3.  Download the **evaluated PDF** with highlighted answers and scores.
