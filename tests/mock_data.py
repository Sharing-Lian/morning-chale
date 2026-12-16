from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.models import (
    ClosingSliceLLM,
    CuratedDigestLLM,
    CuratedItemLLM,
    CuratedSectionLLM,
    FeedFetchResult,
    FetchReport,
    RawArticle,
)


def get_mock_fetch_report(now_dt: datetime | None = None) -> FetchReport:
    """构造贴近真实多源场景的模拟抓取报告，用于 --mock 与单元测试。"""
    base_utc = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)

    articles = [
        RawArticle(
            article_id="N001",
            title="European Central Bank signals slower pace of rate easing amid sticky services inflation",
            url="https://feeds.bbci.co.uk/news/world-europe-mock-ecb-rates",
            summary="ECB policymakers indicated upcoming rate decisions will remain data-dependent as wage growth in services stays elevated.",
            source_name="BBC News World",
            category="global",
            language="en",
            published_at=base_utc - timedelta(hours=3),
        ),
        RawArticle(
            article_id="N002",
            title="Eurozone bond yields edge higher after ECB officials caution against premature cuts",
            url="https://www.theguardian.com/world/mock-ecb-bond-yields",
            summary="Senior central bank officials stressed that core inflation trajectories leave limited room for rapid easing in early 2027.",
            source_name="The Guardian World",
            category="global",
            language="en",
            published_at=base_utc - timedelta(hours=4),
        ),
        RawArticle(
            article_id="N003",
            title="Red Sea shipping detours reshape Asia-Europe maritime insurance and port congestion",
            url="https://rss.nytimes.com/mock-red-sea-maritime-corridors",
            summary="Container carriers extending Cape of Good Hope routings have pushed Mediterranean transshipment hubs near capacity.",
            source_name="NYT World",
            category="global",
            language="en",
            published_at=base_utc - timedelta(hours=6),
        ),
        RawArticle(
            article_id="N004",
            title="Reasoning models shift compute demand from pre-training clusters to test-time inference",
            url="https://www.technologyreview.com/mock-inference-compute-shift/",
            summary="AI labs report that multi-step verification workloads now account for a growing share of total GPU utilization.",
            source_name="MIT Technology Review",
            category="ai_tech",
            language="en",
            published_at=base_utc - timedelta(hours=2),
        ),
        RawArticle(
            article_id="N005",
            title="Show HN: Benchmarking open-weights inference latency across quantized kernels",
            url="https://news.ycombinator.com/mock-quantized-inference",
            summary="Developers shared reproducible throughput comparisons showing memory bandwidth dominates long-context decoding speed.",
            source_name="Hacker News",
            category="ai_tech",
            language="en",
            published_at=base_utc - timedelta(hours=5),
        ),
        RawArticle(
            article_id="N006",
            title="Silicon photonics startups raise fresh capital to ease inter-rack AI cluster bottlenecks",
            url="https://techcrunch.com/mock-silicon-photonics-clusters/",
            summary="Optical interconnects promise lower energy per bit as copper reaches physical limits inside dense accelerator racks.",
            source_name="TechCrunch",
            category="ai_tech",
            language="en",
            published_at=base_utc - timedelta(hours=7),
        ),
        RawArticle(
            article_id="N007",
            title="Browser vendors test hardware-backed provenance watermarks for synthetic media",
            url="https://www.theverge.com/mock-c2pa-browser-provenance",
            summary="Major browser engines are piloting native C2PA signature badges to surface origin metadata without blocking uploads.",
            source_name="The Verge",
            category="ai_tech",
            language="en",
            published_at=base_utc - timedelta(hours=9),
        ),
        RawArticle(
            article_id="N008",
            title="Grid operators strike direct power contracts with hyperscale data-center developers",
            url="https://feeds.content.dowjones.io/mock-grid-hyperscaler-ppa",
            summary="Utilities are locking in long-term capacity payments to finance substation upgrades required by AI campuses.",
            source_name="WSJ Markets",
            category="business",
            language="en",
            published_at=base_utc - timedelta(hours=4),
        ),
        RawArticle(
            article_id="N009",
            title="欧美大型科技公司加速锁定核电与储能长期购电协议",
            url="https://www.ftchinese.com/story/mock-tech-power-ppa",
            summary="算力扩张正在把原本属于传统公用事业的资本开支周期，重新拉回到科技巨头资产负债表上。",
            source_name="FT中文网",
            category="business",
            language="zh",
            published_at=base_utc - timedelta(hours=5),
        ),
        RawArticle(
            article_id="N010",
            title="Asian foundry utilization diverges sharply between leading-edge AI nodes and mature auto chips",
            url="https://www.cnbc.com/mock-foundry-utilization-split.html",
            summary="Capacity below 5nm remains sold out while automotive and industrial analog suppliers continue working down inventory.",
            source_name="CNBC Finance",
            category="business",
            language="en",
            published_at=base_utc - timedelta(hours=8),
        ),
        RawArticle(
            article_id="N011",
            title="Deep-ocean microbial mats convert methane with unexpected catalytic efficiency",
            url="https://www.nature.com/articles/mock-deep-ocean-methane",
            summary="Field samples from hydrothermal vents reveal enzyme complexes operating under extreme pressure with minimal energy loss.",
            source_name="Nature",
            category="horizon",
            language="en",
            published_at=base_utc - timedelta(hours=10),
        ),
        RawArticle(
            article_id="N012",
            title="How mathematicians proved tighter bounds on high-dimensional sphere packings",
            url="https://www.quantamagazine.org/mock-sphere-packing-bounds/",
            summary="A new geometric bridge connects modular forms to error-correcting codes in dimensions long thought intractable.",
            source_name="Quanta Magazine",
            category="horizon",
            language="en",
            published_at=base_utc - timedelta(hours=12),
        ),
        RawArticle(
            article_id="N013",
            title="为什么本地优先（Local-first）笔记工具正在重新赢得长文作者青睐",
            url="https://sspai.com/post/mock-local-first-notes",
            summary="把纯文本与离线索引留回用户硬盘，反而降低了跨设备协作和长期归档的迁移成本。",
            source_name="少数派",
            category="horizon",
            language="zh",
            published_at=base_utc - timedelta(hours=11),
        ),
    ]

    feed_results = [
        FeedFetchResult(name="BBC News World", category="global", url="https://feeds.bbci.co.uk/news/world/rss.xml", ok=True, raw_count=20, recent_count=8),
        FeedFetchResult(name="The Guardian World", category="global", url="https://www.theguardian.com/world/rss", ok=True, raw_count=25, recent_count=10),
        FeedFetchResult(name="NYT World", category="global", url="https://rss.nytimes.com/services/xml/rss/nyt/World.xml", ok=True, raw_count=22, recent_count=9),
        FeedFetchResult(name="The Economist", category="global", url="https://www.economist.com/the-world-this-week/rss.xml", ok=True, raw_count=12, recent_count=5),
        FeedFetchResult(name="Hacker News", category="ai_tech", url="https://hnrss.org/frontpage", ok=True, raw_count=20, recent_count=15),
        FeedFetchResult(name="MIT Technology Review", category="ai_tech", url="https://www.technologyreview.com/feed", ok=True, raw_count=10, recent_count=4),
        FeedFetchResult(name="TechCrunch", category="ai_tech", url="https://techcrunch.com/feed/", ok=True, raw_count=20, recent_count=12),
        FeedFetchResult(name="The Verge", category="ai_tech", url="https://www.theverge.com/rss/index.xml", ok=True, raw_count=18, recent_count=9),
        FeedFetchResult(name="WSJ Markets", category="business", url="https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", ok=True, raw_count=15, recent_count=7),
        FeedFetchResult(name="CNBC Finance", category="business", url="https://www.cnbc.com/id/10000664/device/rss/rss.html", ok=True, raw_count=20, recent_count=11),
        FeedFetchResult(name="FT中文网", category="business", url="https://www.ftchinese.com/rss/news", ok=True, raw_count=16, recent_count=6),
        FeedFetchResult(name="Nature", category="horizon", url="https://www.nature.com/nature.rss", ok=True, raw_count=14, recent_count=5),
        FeedFetchResult(name="Quanta Magazine", category="horizon", url="https://api.quantamagazine.org/feed/", ok=True, raw_count=8, recent_count=3),
        FeedFetchResult(name="少数派", category="horizon", url="https://sspai.com/feed", ok=True, raw_count=12, recent_count=6),
    ]

    return FetchReport(
        fetched_at=base_utc,
        lookback_hours=36,
        total_feeds=len(feed_results),
        succeeded_feeds=len(feed_results),
        failed_feeds=0,
        total_raw_items=sum(r.raw_count for r in feed_results),
        filtered_blocked_count=3,
        deduped_count=4,
        feed_results=feed_results,
        articles=articles,
    )


def get_mock_curated_output() -> CuratedDigestLLM:
    """《经济学人》早报风格的高质量模拟策展结果。"""
    return CuratedDigestLLM(
        daily_pulse="算力竞赛正从芯片参数外溢至电力并网与推理能效，而主要央行的宽松步调则比市场预期更为审慎。",
        estimated_read_minutes=5,
        sections=[
            CuratedSectionLLM(
                category_key="global",
                items=[
                    CuratedItemLLM(
                        title="服务业薪资粘性未消，欧洲央行放缓降息节奏",
                        summary=(
                            "多位欧洲央行（ECB）决策者近日释放信号，强调由于服务业薪资涨幅仍高于目标区间，未来利率路径将严格锚定逐月通胀数据，推动欧元区中长期国债收益率小幅回升。"
                            "市场此前押注的连续快速宽松窗口正在收窄，**高利率维持更久正成为欧洲融资基准。**"
                        ),
                        source_ids=["N001", "N002"],
                    ),
                    CuratedItemLLM(
                        title="红海长期绕行重塑亚欧航运保费与地中海港口格局",
                        summary=(
                            "持续绕道好望角的班轮航线拉长了亚欧单程周转天数，也迫使航运联盟重构中转枢纽分布。地中海西部港口的集装箱吞吐已逼近设计上限，**延误成本正沿供应链向欧洲零售端传导。**"
                        ),
                        source_ids=["N003"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="ai_tech",
                items=[
                    CuratedItemLLM(
                        title="推理阶段算力占比攀升，模型部署重心转向内存带宽",
                        summary=(
                            "多步骤推理模型在商业场景中的普及，使算力消耗重心从一次性预训练加速向长上下文推理迁移。开源社区对量化内核的基准测试显示，**端到端响应瓶颈已转向显存带宽。**"
                        ),
                        source_ids=["N004", "N005"],
                    ),
                    CuratedItemLLM(
                        title="硅光互连加速商业化，缓解万卡集群机柜间铜缆瓶颈",
                        summary=(
                            "随着单机柜加速卡密度不断突破散热与供电阈值，传统铜互连在长距离高速传输中的功耗损失日益凸显。多家硅光初创公司近期获得的融资表明，**光互连正加速下沉至集群内部通道。**"
                        ),
                        source_ids=["N006"],
                    ),
                    CuratedItemLLM(
                        title="主流浏览器试水原生内容溯源标记，对抗合成媒体混淆",
                        summary=(
                            "多家浏览器引擎正测试在页面底层直接读取 C2PA 数字签名，无需改变用户上传流程即可显示图像与视频的原始拍摄元数据。在深度伪造门槛归零的时代，**可验证溯源正取代事后审核成新防线。**"
                        ),
                        source_ids=["N007"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="business",
                items=[
                    CuratedItemLLM(
                        title="科技巨头直签电网与核电长期合约，重塑公用事业投资周期",
                        summary=(
                            "为保障大型数据中心园区的全天候电力供应，欧美超大规模云厂商开始与电网及发电商签订附带变电站建设条款的长期购电协议（PPA）。算力基建的电力饥渴之下，**电力基建开支正并入科技巨头资产负债表。**"
                        ),
                        source_ids=["N008", "N009"],
                    ),
                    CuratedItemLLM(
                        title="晶圆代工产能冷热分化：AI 先进制程满载而车规成熟制程去库",
                        summary=(
                            "亚洲主要晶圆代工厂最新的产能利用率数据显示，5 纳米以下先进制程订单依然排满，而汽车与工业模拟芯片仍在消化过去两年积累的渠道库存。同一轮半导体周期内，**算力与传统需求分化拉大供应链盈利鸿沟。**"
                        ),
                        source_ids=["N010"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="horizon",
                items=[
                    CuratedItemLLM(
                        title="深海热液区微生物演化出高效甲烷催化酶系",
                        summary="《自然》（Nature）最新实地采样显示，极端高压环境下的深海微生物菌群能以极低能量损耗转化甲烷，为常温常压工业生物催化提供了新蓝本。",
                        source_ids=["N011"],
                    ),
                    CuratedItemLLM(
                        title="高维球体堆积问题获得更紧致数学边界",
                        summary="数学家借助模形式与纠错码之间的新几何桥梁，刷新了长期停滞的高维空间最优堆积密度上界，直接惠及高维通信编码理论。",
                        source_ids=["N012"],
                    ),
                    CuratedItemLLM(
                        title="本地优先（Local-first）工具重新赢得长文作者青睐",
                        summary="把纯文本与离线索引放回本地硬盘不仅消除了网络延迟，也降低了长期数字归档被单一云平台锁定的迁移风险。",
                        source_ids=["N013"],
                    ),
                ],
            ),
        ],
        closing_slice=ClosingSliceLLM(
            label="今日数据切片",
            text="在长上下文推理场景下，一次 128K Token 的回答所消耗的显存带宽搬运能量，往往是同等浮点运算本身能耗的十倍以上。",
            attribution="综合 AI 系统架构基准观察",
        ),
    )
