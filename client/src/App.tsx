import { useState, useEffect, useRef } from "react";
import type { ChangeEvent } from "react";
import React from "react";

// Use an environment variable for the API URL, default to localhost for development
const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

interface UploadResponse {
  status: string;
  message: string;
  evaluation_id: string;
}

function App(): React.ReactElement {
  const [answerScript, setAnswerScript] = useState<File | null>(null);
  const [questionPaper, setQuestionPaper] = useState<File | null>(null);
  const [evaluationId, setEvaluationId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [uploadStatus, setUploadStatus] = useState<string>("");
  const [logs, setLogs] = useState<string[]>([]);
  const [isEvaluating, setIsEvaluating] = useState<boolean>(false);
  const logEndRef = useRef<HTMLDivElement>(null);

  // Auto-scroll terminal logs to bottom
  useEffect(() => {
    if (logEndRef.current) {
      logEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [logs]);

  // Handle SSE (Server-Sent Events) for real-time logs
  useEffect(() => {
    let eventSource: EventSource | null = null;

    if (evaluationId && isEvaluating) {
      eventSource = new EventSource(`${API_BASE_URL}/evaluation-logs/${evaluationId}`);

      eventSource.onmessage = (event) => {
        const message = event.data.trim();
        if (message) {
          setLogs((prevLogs) => [...prevLogs, message]);
        }
      };

      eventSource.onerror = () => {
        // SSE naturally closes when the server finishes sending 'None'
        eventSource?.close();
        setIsEvaluating(false);
        setUploadStatus("Evaluation Finished");
      };
    }

    return () => {
      eventSource?.close();
    };
  }, [evaluationId, isEvaluating]);

  const handleFileChange = (
    e: ChangeEvent<HTMLInputElement>,
    type: "answer" | "question"
  ): void => {
    const file = e.target.files?.[0];
    if (file && (file.type === "application/pdf" || file.type.startsWith("image/"))) {
      if (type === "answer") setAnswerScript(file);
      else setQuestionPaper(file);
      setError(null);
    } else if (file) {
      setError("Please upload a valid PDF or Image file (JPG, PNG)");
    }
  };

  const handleUpload = async (): Promise<void> => {
    if (!answerScript || !questionPaper) {
      setError("Please upload both the answer script and question paper.");
      return;
    }

    setIsLoading(true);
    setError(null);
    setUploadStatus("Uploading files to server...");
    setLogs([]);
    setIsEvaluating(false);

    const formData = new FormData();
    formData.append("answer_script", answerScript);
    formData.append("question_paper", questionPaper);

    try {
      const response = await fetch(`${API_BASE_URL}/upload-pdfs/`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "Upload failed");
      }

      const data: UploadResponse = await response.json();
      setEvaluationId(data.evaluation_id);
      setUploadStatus("Evaluation started...");
      setIsEvaluating(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to backend server.");
      setUploadStatus("");
    } finally {
      setIsLoading(false);
    }
  };

  const handleDownload = async (): Promise<void> => {
    if (!evaluationId) return;
    try {
      const response = await fetch(`${API_BASE_URL}/get-evaluated-pdf/${evaluationId}`);
      if (!response.ok) throw new Error("The PDF is not ready or was deleted.");
      
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Graded_Script_${evaluationId.slice(0, 8)}.pdf`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed.");
    }
  };

  const resetAll = () => {
    setAnswerScript(null);
    setQuestionPaper(null);
    setEvaluationId(null);
    setLogs([]);
    setUploadStatus("");
    setError(null);
    setIsEvaluating(false);
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-gray-900 text-gray-100 font-sans">
      <header className="relative bg-gradient-to-r from-blue-700 to-indigo-900 py-10 shadow-2xl">
        <div className="container mx-auto px-4 text-center">
          <h1 className="text-4xl font-extrabold text-white tracking-tight sm:text-5xl">
            Grader<span className="text-blue-400">.ai</span>
          </h1>
          <p className="mt-3 text-blue-100 text-lg opacity-80">
            AI-Powered Handwritten Script Evaluation
          </p>
        </div>
      </header>

      <main className="container mx-auto px-4 py-12 max-w-6xl">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-10">
          
          {/* LEFT COLUMN: UPLOAD */}
          <div className="bg-gray-800/40 backdrop-blur-md rounded-2xl p-8 border border-gray-700 shadow-2xl">
            <h2 className="text-2xl font-bold text-blue-400 mb-6 flex items-center">
              <svg className="w-6 h-6 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
              </svg>
              Input Assets
            </h2>

            <div className="space-y-6">
              <div className="group">
                <label className="block text-sm font-semibold text-gray-400 mb-2 uppercase tracking-wider">Answer Script (PDF/Images)</label>
                <input
                  type="file"
                  onChange={(e) => handleFileChange(e, "answer")}
                  disabled={isLoading || isEvaluating}
                  className="w-full text-sm text-gray-400 file:mr-4 file:py-2.5 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-bold file:bg-blue-600 file:text-white hover:file:bg-blue-500 cursor-pointer bg-gray-900/50 rounded-xl border border-gray-700 p-2"
                />
              </div>

              <div className="group">
                <label className="block text-sm font-semibold text-gray-400 mb-2 uppercase tracking-wider">Question Paper (PDF/Images)</label>
                <input
                  type="file"
                  onChange={(e) => handleFileChange(e, "question")}
                  disabled={isLoading || isEvaluating}
                  className="w-full text-sm text-gray-400 file:mr-4 file:py-2.5 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-bold file:bg-indigo-600 file:text-white hover:file:bg-indigo-500 cursor-pointer bg-gray-900/50 rounded-xl border border-gray-700 p-2"
                />
              </div>

              <div className="pt-4 flex gap-4">
                <button
                  onClick={handleUpload}
                  disabled={isLoading || isEvaluating || !answerScript || !questionPaper}
                  className="flex-1 bg-blue-600 hover:bg-blue-500 disabled:bg-gray-700 text-white font-bold py-4 rounded-xl transition-all shadow-lg transform active:scale-95 flex justify-center items-center gap-2"
                >
                  {isLoading || isEvaluating ? (
                    <span className="flex items-center gap-2">
                      <svg className="animate-spin h-5 w-5" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>
                      {isLoading ? "Uploading..." : "Processing AI..."}
                    </span>
                  ) : "Begin Evaluation"}
                </button>
                
                {(evaluationId && !isEvaluating) && (
                  <button onClick={resetAll} className="px-6 py-4 bg-gray-700 hover:bg-gray-600 rounded-xl font-bold transition-all">
                    Reset
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN: STATUS/LOGS */}
          <div className="bg-gray-800/40 backdrop-blur-md rounded-2xl p-8 border border-gray-700 shadow-2xl flex flex-col">
            <h2 className="text-2xl font-bold text-indigo-400 mb-6 flex items-center">
              <svg className="w-6 h-6 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
              Process Monitor
            </h2>

            <div className="flex-grow space-y-4">
              {error && (
                <div className="bg-red-900/30 border border-red-500/50 text-red-200 p-4 rounded-xl flex gap-3 items-center">
                  <svg className="w-5 h-5 text-red-500 shrink-0" fill="currentColor" viewBox="0 0 20 20"><path fillRule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z" clipRule="evenodd"></path></svg>
                  <p className="text-sm font-medium">{error}</p>
                </div>
              )}

              {uploadStatus && (
                <div className="bg-blue-900/20 border border-blue-500/30 text-blue-200 p-4 rounded-xl flex gap-3 items-center">
                  <div className="w-2 h-2 rounded-full bg-blue-500 animate-pulse"></div>
                  <p className="text-sm font-medium">{uploadStatus}</p>
                </div>
              )}

              {logs.length > 0 && (
                <div className="bg-black/50 rounded-xl border border-gray-700 flex flex-col h-80">
                  <div className="flex items-center gap-1.5 p-3 border-b border-gray-700 bg-gray-800/50 rounded-t-xl">
                    <div className="w-2.5 h-2.5 rounded-full bg-red-500/80"></div>
                    <div className="w-2.5 h-2.5 rounded-full bg-yellow-500/80"></div>
                    <div className="w-2.5 h-2.5 rounded-full bg-green-500/80"></div>
                    <span className="text-[10px] text-gray-500 font-mono ml-2">TERMINAL LOGS</span>
                  </div>
                  <div className="p-4 overflow-y-auto font-mono text-xs text-gray-300 space-y-1.5 scrollbar-thin scrollbar-thumb-gray-700">
                    {logs.map((log, i) => (
                      <div key={i} className="leading-relaxed border-l-2 border-blue-500/20 pl-2">
                        <span className="text-blue-500/50 mr-2">[{new Date().toLocaleTimeString([], {hour12: false})}]</span>
                        {log}
                      </div>
                    ))}
                    <div ref={logEndRef} />
                  </div>
                </div>
              )}

              {evaluationId && !isEvaluating && !isLoading && (
                <button
                  onClick={handleDownload}
                  className="w-full bg-green-600 hover:bg-green-500 text-white font-bold py-4 rounded-xl transition-all shadow-lg flex items-center justify-center gap-2"
                >
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                  </svg>
                  Download Evaluated PDF
                </button>
              )}
            </div>
          </div>

        </div>
      </main>
      
      <footer className="py-8 text-center text-gray-500 text-sm border-t border-gray-800 mt-10">
        &copy; {new Date().getFullYear()} Grader.ai - Automated Academic Evaluation
      </footer>
    </div>
  );
}

export default App;