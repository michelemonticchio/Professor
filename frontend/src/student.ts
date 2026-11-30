import { createStudent } from "./api";

const KEY = "professore.student_id";

/** Un solo "studente" locale per browser: niente autenticazione, come nello Streamlit esistente. */
export async function ensureStudent(): Promise<string> {
  const cached = localStorage.getItem(KEY);
  if (cached) return cached;
  const student = await createStudent();
  localStorage.setItem(KEY, student.id);
  return student.id;
}
