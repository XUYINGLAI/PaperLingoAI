"""启动种子：固定 owner 用户 + 系统术语库（幂等）。"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import GlossaryTerm, User

logger = logging.getLogger("paperlingo.bootstrap")

# 系统术语种子：覆盖 PRD 7.2 的模型/算法/数据集/框架/缩写常见项。
# case_sensitive=True：保证 Transformer 不匹配小写 transformer（普通词）。
SYSTEM_TERMS: list[tuple[str, str, str]] = [
    # (term, category, explanation)
    ("GPT", "model", "生成式预训练 Transformer 模型"),
    ("GPT-4", "model", "OpenAI 的第四代 GPT 模型"),
    ("DeepSeek", "model", "深度求索公司的大语言模型"),
    ("BERT", "model", "基于 Transformer 的双向编码器表示模型"),
    ("LLaMA", "model", "Meta 发布的大语言模型系列"),
    ("Qwen", "model", "阿里巴巴的通义千问大模型系列"),
    ("Transformer", "algorithm", "基于自注意力机制的序列建模架构"),
    ("Attention", "algorithm", "注意力机制"),
    ("ResNet", "algorithm", "残差神经网络"),
    ("YOLO", "algorithm", "单阶段目标检测算法"),
    ("AdamW", "algorithm", "带权重衰减的 Adam 优化器"),
    ("K-means", "algorithm", "K 均值聚类算法"),
    ("LSTM", "algorithm", "长短期记忆网络"),
    ("GRU", "algorithm", "门控循环单元"),
    ("GAN", "algorithm", "生成对抗网络"),
    ("VAE", "algorithm", "变分自编码器"),
    ("SVM", "algorithm", "支持向量机"),
    ("ImageNet", "dataset", "大规模图像分类数据集"),
    ("COCO", "dataset", "通用目标检测与分割数据集"),
    ("GLUE", "dataset", "通用语言理解评估基准"),
    ("SQuAD", "dataset", "斯坦福问答数据集"),
    ("CIFAR-10", "dataset", "10 类小图像分类数据集"),
    ("PyTorch", "framework", "Meta 开源的深度学习框架"),
    ("TensorFlow", "framework", "Google 开源的深度学习框架"),
    ("LangChain", "framework", "大模型应用开发框架"),
    ("LangGraph", "framework", "基于图的大模型 Agent 编排框架"),
    ("FastAPI", "framework", "Python 高性能 Web 框架"),
    ("NumPy", "framework", "Python 数值计算库"),
    ("Keras", "framework", "高层深度学习 API"),
    ("JAX", "framework", "Google 的数值计算与自动微分库"),
    ("Hugging Face", "organization", "开源 AI 模型与工具社区"),
    ("OpenAI", "organization", "人工智能研究公司"),
    ("DeepMind", "organization", "Google 旗下人工智能研究机构"),
    ("Google Brain", "organization", "Google 的深度学习研究团队"),
    ("Microsoft Research", "organization", "微软研究院"),
    ("NLP", "abbreviation", "自然语言处理"),
    ("RAG", "abbreviation", "检索增强生成"),
    ("LLM", "abbreviation", "大语言模型"),
    ("CNN", "abbreviation", "卷积神经网络"),
    ("RNN", "abbreviation", "循环神经网络"),
    ("API", "abbreviation", "应用程序接口"),
    ("GPU", "abbreviation", "图形处理器"),
    ("CPU", "abbreviation", "中央处理器"),
    ("TPU", "abbreviation", "张量处理器"),
    ("SQL", "abbreviation", "结构化查询语言"),
    ("JSON", "abbreviation", "JavaScript 对象表示法"),
    ("HTTP", "abbreviation", "超文本传输协议"),
    ("IEEE", "organization", "电气电子工程师学会"),
]


def seed_owner(session: Session) -> User:
    """按邮箱（大小写不敏感）查找 owner，不存在则创建。"""
    email = settings.seed_owner_email
    user = session.execute(
        select(User).where(func.lower(User.email) == email.lower())
    ).scalar_one_or_none()
    if user is None:
        user = User(email=email, display_name="Owner", password_hash=None)
        session.add(user)
        session.flush()
        logger.info("已创建单用户 owner: %s", email)
    return user


def seed_glossary(session: Session) -> None:
    """写入系统术语；已存在同名全局术语则跳过。"""
    existing = {
        row for (row,) in session.execute(
            select(GlossaryTerm.normalized_term).where(
                GlossaryTerm.owner_user_id.is_(None)
            )
        )
    }
    added = 0
    for term, category, explanation in SYSTEM_TERMS:
        normalized = term.strip().lower()
        if normalized in existing:
            continue
        session.add(GlossaryTerm(
            owner_user_id=None, term=term, normalized_term=normalized,
            explanation=explanation, category=category, source="system",
            protection_mode="protect", case_sensitive=True, enabled=True,
        ))
        added += 1
    if added:
        logger.info("已写入系统术语 %d 条", added)


def bootstrap(session: Session) -> User:
    owner = seed_owner(session)
    seed_glossary(session)
    session.commit()
    return owner
