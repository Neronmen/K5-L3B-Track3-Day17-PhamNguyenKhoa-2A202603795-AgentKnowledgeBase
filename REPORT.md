# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Pham Nguyen Khoa · **MSSV:** 2A202603795 · **Provider / model:** `LLM_PROVIDER=claude-cli`, `MODEL_STRONG=claude-sonnet-5-5`, `MODEL_FAST=claude-haiku-5-5`, `WORKERS=6`, BM25-only (không embedding)



## 0. Đọc repo (mục 0.1)

1. Mọi hệ thống gọi chung `llm.chat()`; năm hệ có retrieval dùng chung `generate()`, `ANSWER_SYSTEM`, model và `max_tokens`, chỉ khác context (`closed_book` có prompt riêng). Token nằm trong `Usage` theo thread; `imap` gộp `Usage` của worker vào bộ đếm của thread gọi, dưới `_lock`.
2. Metadata: `url, title, section, prev, next, links, symbols`. `next` → cạnh `NEXT` và `follow_links`; `links` → `LINKS_TO` và `follow_links`; `symbols` → `MENTIONS`, `MEMBER_OF`, rồi `RELATED`. `prev` không dùng (là chiều ngược của `next`).
3. 13 single_hop, 4 multi_hop, 3 cross_component, 2 aggregation, 2 unanswerable, 1 conflict. Giả thuyết: flat thua ở conflict, multi_hop và cross_component vì bằng chứng nằm ở nhiều trang. (Không ghi trước khi chạy; kết quả ở mục 7 bác bỏ phần lớn.)

## 1. Khám phá corpus

| Section | Trang | Section | Trang | Section | Trang |
|---|---|---|---|---|---|
| timeline-js | 24 | installing | 10 | about | 5 |
| timeline-react | 21 | basics | 8 | graph-nexus | 3 |
| examples | 13 | best-practices | 7 | site | 1 |
| features | 12 | integrations | 6 | **Tổng** | **110** |

Dài nhất: `graph-nexus-timeline-js-api` (41.246 ký tự), ngắn nhất: `examples-teammessages` (105). Gần trùng: **16 cặp**, đều là `timeline-react-*` ↔ `timeline-js-*` (Jaccard 0,52–0,98). Top symbol (số trang): `Chart.load` 12, `Chart.layout` 10, `Chart.foreground` 8; nhiều symbol có 6.

Nhận xét: độ dài lệch gần 400 lần. 16 trang React là bản gần trùng nên có thể chiếm nhiều chỗ trong top-k. Thông tin một chủ đề rải nhiều trang (q23 cần 3 trang gold), và có mâu thuẫn mà bằng chứng của một phía chỉ dài một câu (PDF, mục 4).

## 2. Chunking, BM25, flat RAG

`fixed`: 499 chunk, trung vị 1.200 ký tự; `heading`: 808 chunk, trung vị 386, lớn nhất 3.578 (một khối code/đoạn văn liền không bị cắt). Đo trên cả 23 câu có gold, top-6:

| Câu | Gold | `fixed` recall (hạng gold đầu) | `heading` recall (hạng) |
|---|---|---|---|
| q06 | self-links, graph-centrality | 1,00 (2) | 1,00 (**1**) |
| q07 | graph-centrality | 1,00 (**1**) | 1,00 (2) |
| q10 | 3d-view, map-mode | 0,50 (3) | 0,50 (**1**) |
| q11 | pdf-export, security, third-party | 0,67 (2) | **1,00** (1) |
| q13 | timeline-js-migration | 1,00 (2) | 1,00 (**1**) |
| q18 | deprecation, upgrading | 0,50 (**2**) | 0,50 (4) |
| **23 câu** | | **0,920**; đủ gold 19/23 | **0,935**; đủ gold 20/23 |

`heading` hơn rất ít về recall (khác đúng q11) nhưng context top-6 chỉ khoảng 3.600 so với 6.500 ký tự. Bỏ breadcrumb: recall **không đổi** (0,935), nhưng hạng xấu đi ở q07 (2→3), q10 (1→5), q15 (1→2), tốt lên ở q18 (4→3). Vậy breadcrumb chủ yếu giúp *thứ hạng*: nó đưa tên trang/tính năng vào chunk vốn chỉ viết "the view". Tokenizer tách `webGLSupport` thành `web, gl, support` và giữ cả dạng ghép, nên câu hỏi viết tự nhiên và câu hỏi chép nguyên tên API đều có token khớp.

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 | 1 | `answer` | đủ ngữ cảnh |
| q17 | 4 | search → search → `follow_links(aggregate-links)` → `open_page(aggregate-links)` | hết bước, `sufficient=False`; vẫn trả lời đúng (1,0) |
| q24 | 4 | search × 4 (license, pricing, seat…) | hết bước, `sufficient=False`, từ chối đúng |
| q18 (thêm) | 2 | search → search, lần hai không thêm gì | kẹt |

So với flat: 2,6 so với 1,0 lời gọi; 2.976 so với 1.117 token vào; latency 31,7 so với 11,4 s. Chi phí chỉ 0,0040 so với 0,0038 USD/câu vì judge dùng model fast. Accuracy **giống hệt flat trên cả 25 câu**. 17/25 câu dừng ngay bước 1. Ở q11 judge báo đủ khi chưa thấy trang phản bác: "sufficient" cho *một* câu trả lời không có nghĩa đã kiểm tra mâu thuẫn. Ở q18 judge đòi lịch phát hành cụ thể và không tìm ra "khoảng mỗi năm một bản major".

## 4. Compiled wiki

- Trích `export.md`: *"CONFLICT: PDF export "needs no dependency, since the PDF writer is built into Nexus" [graph-nexus-features-pdf-export] vs "PDF export in Nexus uses PDFKit and can also use SVG-to-PDFKit" [graph-nexus-integrations-third-party-libraries] and "Using PDF chart export requires importing PDFKit…" [graph-nexus-about-security]."*
- Kiểm trang gốc: `features-pdf-export` mục Dependencies ghi "None. The PDF writer is built into Nexus"; `about-security` và `third-party-libraries` đều nêu PDFKit; `installing-upgrading` còn ghi `pdfkit.standalone.js` "Required for PDF export". **Mâu thuẫn có thật.**
- Lint ghi 55 dòng CONFLICT, trong đó có báo động giả: `dependencies-security` tự gọi một mục là "reconcilable" ("no dependencies" chỉ nói core library).
- Chi phí index: 132 lời gọi, 218.536 token vào / 85.299 token ra, 0,688 USD.

## 5. Knowledge graph

1.107 node, 4.415 cạnh (`--no-llm`: 398 / 1.398).

| Node | Số | Quan hệ | Số | Lớp |
|---|---|---|---|---|
| Symbol / Page | 266 / 110 | MENTIONS / LINKS_TO / MEMBER_OF | 434 / 347 / 256 | deterministic |
| Section / Object | 11 / 11 | IN_SECTION / NEXT | 110 / 95 | deterministic (tổng 1.242) |
| Feature / Option / Value | 187 / 141 / 106 | PART_OF / REQUIRES / CONFIGURED_BY | 251 / 235 / 223 | llm |
| Component / Method / Library | 81 / 72 / 60 | DEFAULT_IS / ALTERNATIVE_TO / INCOMPATIBLE_WITH | 115 / 83 / 44 | llm |
| Mode / Event | 34 / 28 | IGNORES / REPLACED_BY | 41 / 22 | llm (tổng 1.014) |
| | | MENTIONED_IN / RELATED | 1.325 / 834 | derived (tổng 2.159) |

- Triple bị loại: sai ontology **0%**, sai evidence **0%** (0/1.014, đếm lại từ cache). Bộ lọc chạy đúng trong test nhưng không loại triple nào ở đây; 64/1.014 (6,3%) evidence không chép nguyên văn và chỉ qua nhờ ngưỡng 70% từ trùng.
- Hữu ích nhất: `view3d INCOMPATIBLE_WITH map mode` (q10); `PDF export REQUIRES PDFKit` (q11); `upgrade verification REQUIRES GraphNexus.info` (q20).
- Sai lọt lưới: `Alpha REPLACED_BY Beta`. Trang chỉ nói *một số* tính năng Alpha *trở thành* Beta, không phải bị gỡ và thay thế. Lọt vì bộ lọc kiểm trích dẫn có trong trang chứ không kiểm trích dẫn có *suy ra* quan hệ.

## 6. GraphRAG

- q11, sáu trang được chọn: `features-pdf-export`, `importing-graph-nexus`, `timeline-react-export`, `third-party-libraries`, `about-security`, `graph-nexus`, đủ 3 gold. Flat top-6 cũng đủ 3 gold, nhưng từ `pdf-export` chỉ lấy chunk *Introduction*; mục *Dependencies* ("None…") không vào. Graph cũng chọn một chunk mỗi trang và cùng trả lời một phía (0,5). Recall mức trang = 1 che mất lỗi mức chunk.
- Bỏ hub cut-off (44 node có bậc > 40, lớn nhất `api-signatures` 211): q10 từ 274 lên 726 node, q11 từ 227 lên 482, q18 từ 137 lên 485. Ở q18, trang gold chỉ vào subgraph khi bỏ cut-off, nhưng vẫn không vào 6 trang cuối. Chạy lại q11/q14/q18: điểm không đổi (0,5 / 0 / 0), tức chỉ thêm nhiễu.
- Vì sao graph thua: ở q14 hai trang gold **là seed**, nhưng textualize xếp trang theo số fact trích dẫn; các nhãn chung (`javascript`, `react`, `component`) kéo trang khác lên và đẩy cả hai ra ngoài (recall 0). Hướng sửa: ưu tiên trang seed khi chọn `MAX_PAGES`. Chưa áp dụng để không tinh chỉnh trên chính bộ câu hỏi chấm.

## 7. Benchmark

| system | accuracy | gold-page recall | latency (s) | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 36% | 0% | 20.60 | 1.0 | 47 / 241 | 0.0025 | 0 |
| flat | 94% | 93% | 11.39 | 1.0 | 1117 / 154 | 0.0038 | 0 |
| agentic | 94% | 94% | 31.69 | 2.6 | 2976 / 249 | 0.0040 | 0 |
| wiki | 86% | 98% | 11.55 | 1.0 | 2478 / 138 | 0.0063 | 0 |
| graph | 84% | 86% | 14.37 | 1.0 | 2664 / 134 | 0.0067 | 0 |
| hybrid | 92% | 98% | 13.47 | 1.0 | 2821 / 165 | 0.0073 | 0 |

1. **Theo loại câu.** single_hop: flat/agentic 100%, wiki 81% (q19 wiki bỏ mất chi tiết, trả "does not cover" = 0). cross_component: flat/agentic/hybrid 100%, graph 67% (q14). multi_hop: graph 62%, các hệ có retrieval khác 88%. conflict (q11) và aggregation: **wiki 100%**, flat 50% và 75%; ở q11 wiki là hệ duy nhất nêu cả hai phía vì mâu thuẫn đã được biên dịch sẵn. unanswerable: cả năm hệ 100%, closed_book 50%.
2. **Recall và accuracy.** Giải thích được một phần: graph đạt 0,92 khi recall = 1 (19 câu) và 0,38 khi < 1 (4 câu). Nhưng wiki recall 98% mà accuracy 86%: q12, q15, q19, q22 có recall 1 mà mất điểm, vì recall đo trang *được trích dẫn* trong wiki, còn bản tóm tắt đã bỏ chi tiết. Flat q07, q11 cũng recall 1 mà chỉ 0,5.
3. **Hoà vốn.** N = chi phí index / (chi phí flat − chi phí hệ, mỗi câu). Wiki: 0,688 / (0,0038 − 0,0063) < 0; graph: 0,8105 / (0,0038 − 0,0067) < 0. **Không bao giờ hoà vốn**: cả hai đắt hơn flat ở mỗi câu vì context dài hơn (2.478 và 2.664 so với 1.117 token). So với agentic cũng vậy. Wiki chỉ đáng nếu giá trị nằm ở việc phát hiện mâu thuẫn.
4. **Kiểm 5 câu của judge.** Rút ngẫu nhiên 5 lượt (seed 2026, bỏ unanswerable): đồng ý **4/5**. flat q08, wiki q13, hybrid q14, flat q04: đều 1 = 1 ✓. Hybrid q17: judge 1, chấm lại **0,5** ✗ vì câu trả lời nói context không xác nhận aggregate links là beta, thiếu một ý chính. *Do trợ lý AI chấm (đã thấy bảng điểm benchmark trước đó nên không hoàn toàn mù), chưa có người chấm độc lập.* Ngoài mẫu, hai ca đáng ngờ của closed_book: q03 = 1 (nói không biết SDK này, đoán "nếu giống KeyLines") và q22 = 0,5 (chủ yếu từ chối). Cả ba đều là judge quá dễ. Judge cùng model với generator còn có thể ưu tiên văn phong của mình và câu dài (Zheng 2023, Panickssery 2024).
5. **Bootstrap 95%** (1.000 lần, bắt cặp theo câu): flat − closed_book +58 điểm [46; 72]; graph − flat −10 [−22; −2]; wiki − flat −8 [−20; +4]; hybrid − flat −2 [−6; 0]; agentic − flat 0. Chỉ hai kết luận đầu có khoảng không chứa 0. Với 25 câu, cần chênh khoảng 10 điểm trở lên (tuỳ phương sai) mới tách khỏi nhiễu.

**Closed_book 36% dù SDK hư cấu:** câu trả lời q03, q04, q05 nêu đích danh KeyLines/ReGraph và đoán trúng mặc định (`organic`, `lens`/`grid`, `selfLinks`). Model có tri thức nền về SDK tương tự, nên 36% là kết hợp tri thức đó và judge dễ tính.

**Bonus, graph thắng:** không đạt. Nhóm multi_hop + cross_component + conflict (n=8): flat 87,5%, hybrid 87,5%, graph 62,5%.

**Bonus, global summaries** (`kb/community_rag.py`): Louvain → 16 cộng đồng (index 16 lời gọi, 0,229 USD), map bằng model fast, reduce bằng model strong. Câu aggregation: q21 = 1,0, q07 = 0, trung bình **50%**, so với flat 75%, graph 75%, wiki 100%. 17 lời gọi/câu, khoảng 31 s, 0,0026 USD/câu. Ở q07 trang gold có trong context (recall 1) nhưng hệ thống vẫn trả "does not cover": tóm tắt có đủ betweenness/PageRank/eigencentrality, nhưng bước map chép điểm thiếu chủ ngữ ("It takes link direction into account…"), nên bước reduce không biết nói về độ đo nào. Prompt map cần bắt mỗi điểm nêu tên chủ thể; chưa sửa để giữ kết quả đo trung thực. Hai câu này hỏi danh sách trong *một* trang (gold 1 trang), không phải câu bao quát corpus, nên không phải thế mạnh của global search.

**Giới hạn:** 25 câu (conflict chỉ 1), một lần chạy, judge cùng model. Token của `claude-cli` ước lượng (~4 ký tự/token, không tính thinking), giá là bảng mặc định trong `.env`, nên chi phí chỉ để so tương đối. Latency gồm cả khởi động CLI, tranh chấp 6 luồng và một lần gián đoạn do hết quota.

## 8. Khuyến nghị

Với một bộ tài liệu SDK thật cỡ này, tôi sẽ chọn **flat RAG (heading chunk + BM25)**: 94%, 0,0038 USD/câu, không tốn LLM để index, và không hệ nào hơn có ý nghĩa thống kê. Agentic trả đúng bằng flat với latency gần gấp ba, nên chỉ bật khi câu hỏi khó. Tôi vẫn chạy **biên dịch wiki định kỳ như một công cụ lint tài liệu** (0,69 USD mỗi lần), vì nó là hệ duy nhất bắt được mâu thuẫn PDF ở q11, nhưng không dùng nó thay chunk gốc vì mất chi tiết (q12, q19, q22). Graph chỉ đáng thử lại sau khi sửa cách chọn trang (q14) và khi có nhiều câu nhiều bước thật sự hơn.
