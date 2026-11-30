import type {
  AreaOut,
  AttemptOut,
  ChatMessageOut,
  ConceptOut,
  CostsOut,
  CourseOut,
  GraphOut,
  JobOut,
  LessonOut,
  ProgressOut,
  QuestionOut,
  StudentOut,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new ApiError(res.status, text || res.statusText);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// --- aree -------------------------------------------------------------------
export const listAreas = () => request<AreaOut[]>("GET", "/areas");
export const createArea = (name: string) => request<AreaOut>("POST", "/areas", { name });
export const deleteArea = (id: string) => request<void>("DELETE", `/areas/${id}`);

// --- corsi (materie) ----------------------------------------------------------
export const listCourses = () => request<CourseOut[]>("GET", "/courses");
export const createCourse = (payload: {
  name: string;
  source_path: string;
  language?: string;
  area_id?: string | null;
}) => request<CourseOut>("POST", "/courses", payload);
export const updateCourse = (id: string, payload: { name?: string; area_id?: string | null }) =>
  request<CourseOut>("PATCH", `/courses/${id}`, payload);
export const startIngestion = (courseId: string) =>
  request<JobOut>("POST", `/courses/${courseId}/ingest`);
export const startGraph = (courseId: string) =>
  request<JobOut>("POST", `/courses/${courseId}/build-graph`);
export const listJobs = (courseId: string) => request<JobOut[]>("GET", `/courses/${courseId}/jobs`);
export const getGraph = (courseId: string) => request<GraphOut>("GET", `/courses/${courseId}/graph`);
export const getSyllabus = (courseId: string) =>
  request<ConceptOut[]>("GET", `/courses/${courseId}/syllabus`);

// --- chat di materia ----------------------------------------------------------
export const getChat = (courseId: string, studentId: string) =>
  request<ChatMessageOut[]>("GET", `/courses/${courseId}/chat?student_id=${studentId}`);
export const sendChat = (courseId: string, studentId: string, message: string) =>
  request<ChatMessageOut>("POST", `/courses/${courseId}/chat`, { student_id: studentId, message });

// --- lezioni --------------------------------------------------------------
export const createLesson = (conceptId: string, regenerate = false) =>
  request<LessonOut>("POST", `/lessons/concept/${conceptId}${regenerate ? "?regenerate=true" : ""}`);

// --- pratica ---------------------------------------------------------------
export const createStudent = (name = "studente") =>
  request<StudentOut>("POST", "/practice/students", { name });
export const generateQuestions = (conceptId: string, n = 5) =>
  request<QuestionOut[]>("POST", `/practice/concept/${conceptId}/questions?n=${n}`);
export const answerQuestion = (questionId: string, studentId: string, response: string) =>
  request<AttemptOut>("POST", `/practice/questions/${questionId}/answer`, {
    student_id: studentId,
    response,
  });

// --- progressi ---------------------------------------------------------------
export const getProgress = (studentId: string, courseId: string) =>
  request<ProgressOut>("GET", `/progress/${studentId}/course/${courseId}`);
export const getCosts = () => request<CostsOut>("GET", "/progress/costs");
