"""Dictionary-based skill extraction.

Not clever, but predictable: the same list is used for jobs and resumes, so a skill only
counts as "matched" if it's literally in both. Left out on purpose: "go", "r" and "c"
(too many false hits in normal English).
"""

import re

# canonical name -> regex alternatives (matched on lowercased text)
SKILLS: dict[str, list[str]] = {
    "Python": [r"python"],
    "Java": [r"java"],
    "JavaScript": [r"javascript", r"js"],
    "TypeScript": [r"typescript"],
    "C++": [r"c\+\+", r"cpp"],
    "C#": [r"c#", r"\.net", r"dotnet"],
    "Golang": [r"golang"],
    "Rust": [r"rust"],
    "Kotlin": [r"kotlin"],
    "Swift": [r"swift"],
    "Scala": [r"scala"],
    "Ruby": [r"ruby", r"rails", r"ruby on rails"],
    "PHP": [r"php", r"laravel"],
    "SQL": [r"sql"],
    "PostgreSQL": [r"postgres", r"postgresql"],
    "MySQL": [r"mysql"],
    "MongoDB": [r"mongodb", r"mongo"],
    "Redis": [r"redis"],
    "Elasticsearch": [r"elasticsearch", r"opensearch"],
    "Kafka": [r"kafka"],
    "Spark": [r"spark", r"pyspark"],
    "Airflow": [r"airflow"],
    "dbt": [r"dbt"],
    "Snowflake": [r"snowflake"],
    "BigQuery": [r"bigquery"],
    "React": [r"react", r"react\.?js"],
    "React Native": [r"react native"],
    "Next.js": [r"next\.?js"],
    "Vue": [r"vue", r"vue\.?js"],
    "Angular": [r"angular"],
    "Node.js": [r"node\.?js"],
    "HTML/CSS": [r"html", r"css", r"tailwind"],
    "Django": [r"django"],
    "Flask": [r"flask"],
    "FastAPI": [r"fastapi"],
    "Spring": [r"spring boot", r"spring framework"],
    "GraphQL": [r"graphql"],
    "REST APIs": [r"rest apis?", r"restful", r"rest services"],
    "gRPC": [r"grpc"],
    "Microservices": [r"microservices?"],
    "Distributed Systems": [r"distributed systems?"],
    "System Design": [r"system design"],
    "Data Structures & Algorithms": [r"data structures", r"algorithms", r"dsa"],
    "Docker": [r"docker", r"containers?"],
    "Kubernetes": [r"kubernetes", r"k8s"],
    "Terraform": [r"terraform"],
    "AWS": [r"aws", r"amazon web services"],
    "GCP": [r"gcp", r"google cloud"],
    "Azure": [r"azure"],
    "Linux": [r"linux", r"unix"],
    "Git": [r"git", r"github"],
    "CI/CD": [r"ci/cd", r"ci cd", r"github actions", r"jenkins"],
    "Android": [r"android"],
    "iOS": [r"ios"],
    "Flutter": [r"flutter"],
    "Machine Learning": [r"machine learning", r"ml"],
    "Deep Learning": [r"deep learning", r"neural networks?"],
    "PyTorch": [r"pytorch"],
    "TensorFlow": [r"tensorflow", r"keras"],
    "scikit-learn": [r"scikit-learn", r"sklearn"],
    "Pandas": [r"pandas"],
    "NumPy": [r"numpy"],
    "NLP": [r"nlp", r"natural language processing"],
    "Computer Vision": [r"computer vision", r"opencv"],
    "LLMs": [r"llms?", r"large language models?", r"gpt", r"generative ai", r"genai"],
    "RAG": [r"rag", r"retrieval[- ]augmented generation"],
    "Embeddings": [r"embeddings?", r"vector search", r"semantic search"],
    "Vector Databases": [r"vector databases?", r"pgvector", r"pinecone", r"weaviate", r"qdrant",
                         r"chroma(?:db)?", r"faiss", r"milvus"],
    "LangChain": [r"langchain", r"langgraph"],
    "LlamaIndex": [r"llamaindex", r"llama index"],
    "Prompt Engineering": [r"prompt engineering", r"prompting"],
    "Fine-tuning": [r"fine[- ]?tuning", r"lora"],
    "Hugging Face": [r"hugging ?face", r"transformers library"],
    "MLOps": [r"mlops", r"mlflow", r"kubeflow"],
    "Recommender Systems": [r"recommend(?:er|ation) systems?", r"recommendation engines?"],
    "Search": [r"information retrieval", r"search ranking", r"ranking"],
    "Statistics": [r"statistics", r"statistical", r"a/b testing"],
    "Excel": [r"excel(?! in\b| at\b)"],
    "Tableau": [r"tableau"],
    "Power BI": [r"power ?bi"],
    "Figma": [r"figma"],
}

# word boundary that also treats + # . as part of a word (so "sql" doesn't match "postgresql",
# "java" doesn't match "javascript" and "c++" is matched whole)
_PATTERNS = {
    name: re.compile(r"(?<![a-z0-9+#.])(?:" + "|".join(alts) + r")(?![a-z0-9+#])")
    for name, alts in SKILLS.items()
}


def extract_skills(text: str) -> list[str]:
    t = text.lower()
    return sorted(name for name, pattern in _PATTERNS.items() if pattern.search(t))
