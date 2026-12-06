export const SEARCH_MODES = ["keyword", "vector", "hybrid", "hybrid_rerank"];
export const DEFAULT_SEARCH_MODE = "hybrid_rerank";
export const MAX_QUESTION_LENGTH = 500;
export const SEARCH_MODE_LABELS = {
  keyword: "Keyword (BM25)",
  vector: "Meaning (vector)",
  hybrid: "Hybrid",
  hybrid_rerank: "Hybrid + rerank",
};
