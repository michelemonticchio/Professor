// Mirror di professore/schemas.py — tenere in sync a mano quando cambia l'API.

export interface AreaOut {
  id: string;
  name: string;
  order_index: number;
  created_at: string;
}

export interface CourseOut {
  id: string;
  area_id: string | null;
  name: string;
  source_path: string;
  status: string;
  language: string;
  stats: Record<string, unknown>;
  created_at: string;
}

export interface JobOut {
  id: string;
  course_id: string | null;
  kind: string;
  status: string;
  progress: number;
  total: number;
  message: string;
  cost_usd: number;
  created_at: string;
  finished_at: string | null;
}

export interface ConceptOut {
  id: string;
  slug: string;
  name: string;
  summary: string;
  kind: string;
  difficulty: number;
  order_index: number | null;
  depth: number;
}

export interface GraphEdgeOut {
  src: string;
  dst: string;
  confidence: number;
  removed_by_cycle_break: boolean;
}

export interface GraphOut {
  concepts: ConceptOut[];
  edges: GraphEdgeOut[];
  stats: Record<string, unknown>;
}

export interface Citation {
  marker: string;
  chunk_id: string;
  source: string;
  page_start: number | null;
  page_end: number | null;
}

export interface LessonOut {
  id: string;
  concept_id: string;
  title: string;
  body_md: string;
  citations: Citation[];
  groundedness: number | null;
  model: string;
  version: number;
  created_at: string;
}

export interface QuestionOut {
  id: string;
  concept_id: string;
  kind: "aperta" | "scelta_multipla" | "vero_falso" | "esercizio";
  prompt: string;
  options: string[] | null;
  difficulty: number;
}

export interface AttemptOut {
  id: string;
  question_id: string;
  concept_id: string;
  score: number;
  correct: boolean;
  feedback: string;
  misconceptions: string[];
}

export interface StudentOut {
  id: string;
  name: string;
}

export interface ChatMessageOut {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  created_at: string;
}

export interface ReviewItem {
  concept_id: string;
  p_known: number;
  next_review: string | null;
}

export interface UpNextItem {
  concept_id: string;
  slug: string;
  name: string;
  order_index: number | null;
  p_known: number;
  missing_prerequisites: string[];
}

export interface ProgressDetailItem {
  slug: string;
  name: string;
  order_index: number | null;
  p_known: number;
  attempts: number;
  correct: number;
  next_review: string | null;
}

export interface ProgressOut {
  review: ReviewItem[];
  up_next: UpNextItem[];
  blocked: UpNextItem[];
  progress: {
    concepts_total: number;
    concepts_mastered: number;
    concepts_started: number;
    average_mastery: number;
  };
  detail?: ProgressDetailItem[];
}

export interface CostsOut {
  total_usd: number;
  by_purpose: {
    purpose: string;
    model: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cache_read_tokens: number;
    cost_usd: number;
  }[];
}
