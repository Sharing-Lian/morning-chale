from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.models import (
    BriefingPointLLM,
    ClosingSliceLLM,
    CuratedDigestLLM,
    CuratedItemLLM,
    CuratedSectionLLM,
    DayAheadItemLLM,
    FeedFetchResult,
    FetchReport,
    RawArticle,
)


def get_mock_fetch_report(now_dt: datetime | None = None) -> FetchReport:
    """构造贴近真实多源场景的天河 4 分类（18 源）模拟抓取报告。"""
    base_utc = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)

    articles = [
        # --- world (N001 - N003) ---
        RawArticle(
            article_id="N001",
            title="European Central Bank signals slower pace of rate easing amid sticky services inflation",
            url="https://feeds.bbci.co.uk/news/world-europe-mock-ecb-rates",
            summary="ECB policymakers indicated upcoming rate decisions will remain data-dependent as wage growth in services stays elevated.",
            source_name="BBC News World",
            category="world",
            language="en",
            published_at=base_utc - timedelta(hours=3),
        ),
        RawArticle(
            article_id="N002",
            title="Eurozone bond yields edge higher after ECB officials caution against premature cuts",
            url="https://www.theguardian.com/world/mock-ecb-bond-yields",
            summary="Senior central bank officials stressed that core inflation trajectories leave limited room for rapid easing in early 2027.",
            source_name="The Guardian World",
            category="world",
            language="en",
            published_at=base_utc - timedelta(hours=4),
        ),
        RawArticle(
            article_id="N003",
            title="Red Sea shipping detours reshape Asia-Europe maritime insurance and port congestion",
            url="https://rss.nytimes.com/mock-red-sea-maritime-corridors",
            summary="Container carriers extending Cape of Good Hope routings have pushed Mediterranean transshipment hubs near capacity.",
            source_name="NYT World",
            category="world",
            language="en",
            published_at=base_utc - timedelta(hours=6),
        ),
        # --- china (N004 - N006) ---
        RawArticle(
            article_id="N004",
            title="粤港澳大湾区加速推进科研算力节点互联与跨境数据试点",
            url="https://www.ftchinese.com/story/mock-gba-compute-corridor",
            summary="华南多个科创园区近期扩容公开数据集与行业大模型公共服务底座，重点服务智能制造与现代农业。",
            source_name="FT中文网",
            category="china",
            language="zh",
            published_at=base_utc - timedelta(hours=5),
        ),
        RawArticle(
            article_id="N005",
            title="Greater Bay Area expands cold-chain logistics links across Guangdong manufacturing hubs",
            url="https://www.scmp.com/news/china/mock-gba-coldchain",
            summary="New rail-sea customs clearance pilots cut cross-border transit times for high-value fresh produce and biopharma shipments.",
            source_name="SCMP China",
            category="china",
            language="en",
            published_at=base_utc - timedelta(hours=6),
        ),
        RawArticle(
            article_id="N006",
            title="为什么本地优先（Local-first）知识库工具重新赢得国内团队青睐",
            url="https://sspai.com/post/mock-local-first-notes",
            summary="将纯文本与离线索引留回本地硬盘不仅降低了云端锁定风险，也显著提升了移动端长文梳理效率。",
            source_name="少数派",
            category="china",
            language="zh",
            published_at=base_utc - timedelta(hours=7),
        ),
        # --- tech (N007 - N011) ---
        RawArticle(
            article_id="N007",
            title="Reasoning models shift compute demand from pre-training clusters to test-time inference",
            url="https://www.technologyreview.com/mock-inference-compute-shift/",
            summary="AI labs report that multi-step verification workloads now account for a growing share of total GPU utilization.",
            source_name="MIT Technology Review",
            category="tech",
            language="en",
            published_at=base_utc - timedelta(hours=2),
        ),
        RawArticle(
            article_id="N008",
            title="Show HN: Benchmarking open-weights inference latency across quantized kernels",
            url="https://news.ycombinator.com/mock-quantized-inference",
            summary="Developers shared reproducible throughput comparisons showing memory bandwidth dominates long-context decoding speed.",
            source_name="Hacker News",
            category="tech",
            language="en",
            published_at=base_utc - timedelta(hours=5),
        ),
        RawArticle(
            article_id="N009",
            title="Silicon photonics startups raise fresh capital to ease inter-rack AI cluster bottlenecks",
            url="https://techcrunch.com/mock-silicon-photonics-clusters/",
            summary="Optical interconnects promise lower energy per bit as copper reaches physical limits inside dense accelerator racks.",
            source_name="TechCrunch",
            category="tech",
            language="en",
            published_at=base_utc - timedelta(hours=7),
        ),
        RawArticle(
            article_id="N010",
            title="Browser vendors test hardware-backed provenance watermarks for synthetic media",
            url="https://www.theverge.com/mock-c2pa-browser-provenance",
            summary="Major browser engines are piloting native C2PA signature badges to surface origin metadata without blocking uploads.",
            source_name="The Verge",
            category="tech",
            language="en",
            published_at=base_utc - timedelta(hours=9),
        ),
        RawArticle(
            article_id="N011",
            title="Grid operators strike direct power contracts with hyperscale data-center developers",
            url="https://feeds.content.dowjones.io/mock-grid-hyperscaler-ppa",
            summary="Utilities are locking in long-term capacity payments to finance substation upgrades required by AI campuses.",
            source_name="WSJ Markets",
            category="tech",
            language="en",
            published_at=base_utc - timedelta(hours=4),
        ),
        # --- agritech (N012 - N014) ---
        RawArticle(
            article_id="N012",
            title="Genomic selection accelerates heat-tolerant rice breeding for humid subtropical paddies",
            url="https://www.nature.com/articles/mock-heat-tolerant-rice",
            summary="Field trials show molecular-designed rice lines improve lodging resistance and raise yield per mu by 12 percent.",
            source_name="Nature Plants",
            category="agritech",
            language="en",
            published_at=base_utc - timedelta(hours=8),
        ),
        RawArticle(
            article_id="N013",
            title="Soil moisture sensor networks cut greenhouse irrigation water use by 18 percent",
            url="https://www.sciencedaily.com/releases/mock-smart-drip-irrigation.htm",
            summary="Closed-loop fertigation controllers dynamically match water supply to crop transpiration across growth stages.",
            source_name="ScienceDaily Agriculture",
            category="agritech",
            language="en",
            published_at=base_utc - timedelta(hours=10),
        ),
        RawArticle(
            article_id="N014",
            title="Multispectral drone patrols reach 96 percent accuracy in early crop disease detection",
            url="https://phys.org/news/mock-drone-crop-multispectral.html",
            summary="Lightweight edge vision models onboard agricultural drones flag fungal stress weeks before visible leaf lesions.",
            source_name="Phys.org Agriculture",
            category="agritech",
            language="en",
            published_at=base_utc - timedelta(hours=11),
        ),
    ]

    feed_results = [
        FeedFetchResult(name="BBC News World", category="world", url="https://feeds.bbci.co.uk/news/world/rss.xml", ok=True, raw_count=20, recent_count=8),
        FeedFetchResult(name="The Guardian World", category="world", url="https://www.theguardian.com/world/rss", ok=True, raw_count=25, recent_count=10),
        FeedFetchResult(name="NYT World", category="world", url="https://rss.nytimes.com/services/xml/rss/nyt/World.xml", ok=True, raw_count=22, recent_count=9),
        FeedFetchResult(name="The Economist", category="world", url="https://www.economist.com/the-world-this-week/rss.xml", ok=True, raw_count=12, recent_count=5),
        FeedFetchResult(name="FT中文网", category="china", url="https://www.ftchinese.com/rss/news", ok=True, raw_count=16, recent_count=6),
        FeedFetchResult(name="SCMP China", category="china", url="https://www.scmp.com/rss/4/feed", ok=True, raw_count=20, recent_count=9),
        FeedFetchResult(name="SCMP GBA & HK", category="china", url="https://www.scmp.com/rss/2/feed", ok=True, raw_count=18, recent_count=7),
        FeedFetchResult(name="少数派", category="china", url="https://sspai.com/feed", ok=True, raw_count=12, recent_count=6),
        FeedFetchResult(name="Hacker News", category="tech", url="https://hnrss.org/frontpage", ok=True, raw_count=20, recent_count=15),
        FeedFetchResult(name="MIT Technology Review", category="tech", url="https://www.technologyreview.com/feed", ok=True, raw_count=10, recent_count=4),
        FeedFetchResult(name="TechCrunch", category="tech", url="https://techcrunch.com/feed/", ok=True, raw_count=20, recent_count=12),
        FeedFetchResult(name="The Verge", category="tech", url="https://www.theverge.com/rss/index.xml", ok=True, raw_count=18, recent_count=9),
        FeedFetchResult(name="WSJ Markets", category="tech", url="https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", ok=True, raw_count=15, recent_count=7),
        FeedFetchResult(name="CNBC Finance", category="tech", url="https://www.cnbc.com/id/10000664/device/rss/rss.html", ok=True, raw_count=20, recent_count=11),
        FeedFetchResult(name="Phys.org Agriculture", category="agritech", url="https://phys.org/rss-feed/biology-news/agriculture/", ok=True, raw_count=14, recent_count=6),
        FeedFetchResult(name="ScienceDaily Agriculture", category="agritech", url="https://www.sciencedaily.com/rss/plants_animals/agriculture_and_food.xml", ok=True, raw_count=14, recent_count=5),
        FeedFetchResult(name="Nature Plants", category="agritech", url="https://www.nature.com/nplants.rss", ok=True, raw_count=8, recent_count=4),
        FeedFetchResult(name="Nature Food", category="agritech", url="https://www.nature.com/natfood.rss", ok=True, raw_count=8, recent_count=3),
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
    """《经济学人》早报 + 广州天河 6 模块风格的高质量模拟策展结果。"""
    return CuratedDigestLLM(
        daily_pulse="算力竞赛正从芯片参数外溢至电力并网与推理能效，粤港澳跨境冷链与分子育种同步提速。",
        estimated_read_minutes=5,
        briefing_points=[
            BriefingPointLLM(
                text="欧洲央行谨慎放缓降息步调，红海航运长期绕行推高地中海枢纽压力；大湾区扩容算力与跨境冷链网络。",
                section_key="world",
            ),
            BriefingPointLLM(
                text="推理算力需求转向显存带宽，硅光互连与直接购电协议成为云基础设施扩容关键抓手。",
                section_key="tech",
            ),
            BriefingPointLLM(
                text="耐湿热分子育种助推水稻亩产提升 12%，精准滴灌与多光谱无人机巡田加速落地。",
                section_key="agritech",
            ),
        ],
        sections=[
            CuratedSectionLLM(
                category_key="world",
                items=[
                    CuratedItemLLM(
                        title="服务业薪资粘性未消，欧洲央行放缓降息节奏",
                        tag="货币政策",
                        summary=(
                            "多位欧洲央行（ECB）决策者近日释放信号，强调由于服务业薪资涨幅仍高于目标区间，未来利率路径将严格锚定逐月通胀数据，推动欧元区中长期国债收益率小幅回升。"
                            "市场此前押注的连续快速宽松窗口正在收窄，**高利率维持更久正成为欧洲融资基准。**"
                        ),
                        source_ids=["N001", "N002"],
                    ),
                    CuratedItemLLM(
                        title="红海长期绕行重塑亚欧航运保费与地中海港口格局",
                        tag="地缘航运",
                        summary=(
                            "持续绕道好望角的班轮航线拉长了亚欧单程周转天数，也迫使航运联盟重构中转枢纽分布。地中海西部港口的集装箱吞吐已逼近设计上限，**延误成本正沿供应链向欧洲零售端传导。**"
                        ),
                        source_ids=["N003"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="china",
                items=[
                    CuratedItemLLM(
                        title="粤港澳大湾区推进科研算力节点互联与行业数字底座建设",
                        tag="广州天河 · 科创产业",
                        summary=(
                            "华南科创园区近期集中扩容跨机构科研数据开放平台与智算服务节点，重点向智能制造与现代农业场景开放模型推理接口。"
                            "要素协同加速的背景下，**区域算力正转化为垂直产业基础设施。**"
                        ),
                        source_ids=["N004"],
                    ),
                    CuratedItemLLM(
                        title="大湾区跨境海铁联运冷链试点落地，生鲜与生物制品通关提速",
                        tag="大湾区 · 物流网络",
                        summary=(
                            "珠三角制造中心与港口海关启动新一轮直通通关试点，压缩高附加值生鲜农产品和生物医药温控货柜的口岸停留时间。"
                            "冷链周转效率改善后，**粤港澳生鲜供应链半径进一步向内陆延伸。**"
                        ),
                        source_ids=["N005"],
                    ),
                    CuratedItemLLM(
                        title="本地优先知识工具重新赢得国内团队青睐，离线索引成长期资产",
                        tag="数字工具 · 生产力",
                        summary=(
                            "越来越多长文作者与工程团队将纯文本档案及离线索引迁回本地存储，降低长期工作流被单一云端格式锁定的成本。"
                            "轻量化客户端回潮显示，**数据主权与低延迟体验重回选型核心。**"
                        ),
                        source_ids=["N006"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="tech",
                items=[
                    CuratedItemLLM(
                        title="推理阶段算力占比攀升，模型部署重心转向内存带宽",
                        tag="推理架构",
                        metric="显存瓶颈凸显",
                        summary=(
                            "多步骤推理模型在商业场景中的普及，使算力消耗重心从一次性预训练加速向长上下文推理迁移。开源社区对量化内核的基准测试显示，**端到端响应瓶颈已转向显存带宽。**"
                        ),
                        source_ids=["N007", "N008"],
                    ),
                    CuratedItemLLM(
                        title="硅光互连加速商业化，缓解万卡集群机柜间铜缆瓶颈",
                        tag="光互连",
                        metric="低功耗传输",
                        summary=(
                            "随着单机柜加速卡密度不断突破散热与供电阈值，传统铜互连在长距离高速传输中的功耗损失日益凸显。多家硅光初创公司近期获得的融资表明，**光互连正加速下沉至集群内部通道。**"
                        ),
                        source_ids=["N009"],
                    ),
                    CuratedItemLLM(
                        title="主流浏览器试水原生内容溯源标记，对抗合成媒体混淆",
                        tag="内容溯源",
                        metric="C2PA 试点",
                        summary=(
                            "多家浏览器引擎正测试在页面底层直接读取 C2PA 数字签名，无需改变用户上传流程即可显示图像与视频的原始拍摄元数据。在深度伪造门槛归零的时代，**可验证溯源正取代事后审核成新防线。**"
                        ),
                        source_ids=["N010"],
                    ),
                    CuratedItemLLM(
                        title="云厂商直签电网与储能长期购电协议，重塑能源基建周期",
                        tag="算力能源",
                        metric="PPA 长期直签",
                        summary=(
                            "为保障大型数据中心园区的全天候电力供应，超大规模云厂商开始与电网及发电商签订附带变电站建设条款的长期购电协议（PPA）。算力基建电力饥渴之下，**电力基建开支正并入科技企业账目。**"
                        ),
                        source_ids=["N011"],
                    ),
                ],
            ),
            CuratedSectionLLM(
                category_key="agritech",
                items=[
                    CuratedItemLLM(
                        title="全基因组选择加速耐湿热丝苗米育种，抗倒伏与亩产同步增强",
                        tag="分子育种",
                        metric="亩产 +12%",
                        summary=(
                            "华南农科田间试验显示，借助高通量基因组选择培育的新型丝苗米品系兼顾高湿高温抗逆性与米质风味，多点实测亩产较对照提升 12%。"
                            "分子设计正压缩传统育种周期，**种业研发全面迈向精准预测阶段。**"
                        ),
                        source_ids=["N012"],
                    ),
                    CuratedItemLLM(
                        title="温室土壤墒情传感网与智能水肥一体化实现显著节水降耗",
                        tag="设施农业",
                        metric="节水 18%",
                        summary=(
                            "现代化温室依托实时土壤电导率与蒸腾模型动态调整滴灌处方，使设施园艺平均灌溉用水减少 18% 且降低氮磷面源流失。"
                            "数据闭环控制普及后，**精细水肥管理正成为设施农业降本关键。**"
                        ),
                        source_ids=["N013"],
                    ),
                    CuratedItemLLM(
                        title="农用无人机搭载多光谱视觉模型，实现病虫害潜伏期高精识别",
                        tag="低空农机",
                        metric="识别率 96%",
                        summary=(
                            "轻量化边缘视觉算法与多光谱相机结合，使低空巡田无人机可在叶片出现明显病斑前识别早期真菌胁迫，综合检出准确率达 96%。"
                            "早发现机制持续推广下，**精准变量施药正替代大水漫灌式防虫。**"
                        ),
                        source_ids=["N014"],
                    ),
                ],
            ),
        ],
        day_ahead=[
            DayAheadItemLLM(
                time="09:30 CST · 广州天河",
                title="粤港澳大湾区智慧农科与产业协同交流会",
                desc="聚焦分子育种田间转化、设施农业传感网络与天河都市现代农业融合示范。",
                is_agri=True,
            ),
            DayAheadItemLLM(
                time="15:00 CST · 欧洲窗口",
                title="欧元区通胀细项与能源航运保费最新口径跟踪",
                desc="关注欧洲央行管委后续表态，以及红海航线改道对地中海港口拥堵的量化评估。",
                is_agri=False,
            ),
            DayAheadItemLLM(
                time="21:30 CST · 全球窗口",
                title="全球推理算力集群与电网直签 PPA 动向更新",
                desc="跟进云厂商能效基准披露，以及硅光互连供应链的近期扩产进度。",
                is_agri=False,
            ),
        ],
        closing_slice=ClosingSliceLLM(
            label="今日数据切片",
            text="在长上下文推理场景下，一次 128K Token 的回答所消耗的显存带宽搬运能量，往往是同等浮点运算本身能耗的十倍以上。",
            attribution="综合 AI 系统架构基准观察",
        ),
    )
