from sentence_transformers import CrossEncoder, SentenceTransformer

from ai_service.embeddings import EmbeddingModel, Vector, check_dimensions, text_prefixes
from ai_service.keyword_index import KeywordIndexCache
from ai_service.reranking import Reranker
from ai_service.search import SearchTools
from ai_service.settings import ApiSettings

DEVICE = "cpu"


def load_embedding_model(model_name: str) -> EmbeddingModel:
    model = SentenceTransformer(model_name, device=DEVICE)
    query_prefix, passage_prefix = text_prefixes(model_name)

    def encode(texts: list[str]) -> list[Vector]:
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()

    return EmbeddingModel(
        name=model_name,
        dimensions=model.get_embedding_dimension(),
        encode=encode,
        query_prefix=query_prefix,
        passage_prefix=passage_prefix,
    )


def load_checked_embedding_model(model_name: str, expected_dimensions: int) -> EmbeddingModel:
    model = load_embedding_model(model_name)
    check_dimensions(model, expected_dimensions)
    return model


def load_reranker(model_name: str) -> Reranker:
    model = CrossEncoder(model_name, device=DEVICE)

    def score(question: str, texts: list[str]) -> list[float]:
        pairs = [(question, text) for text in texts]
        return model.predict(pairs, show_progress_bar=False).tolist()

    return Reranker(name=model_name, score=score)


def load_search_tools(settings: ApiSettings) -> SearchTools:
    return SearchTools(
        embedding_model=load_checked_embedding_model(
            settings.embedding.model, settings.embedding.dimensions
        ),
        reranker=load_reranker(settings.reranker_model),
        keyword_indexes=KeywordIndexCache(),
    )
