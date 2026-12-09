# Literature Review Sources: ChronoLegal Stage-I, Chapters 1 and 2

Verified on 28 October 2026. Numbers match the reference list in `ChronoLegal_Stage_I_Chapters_1_2.docx`, where references are numbered in order of first citation.

- **Reviewed papers:** 20, all published 2020-2025. 19 are peer-reviewed; 1 is a preprint ([1], LegalBench-RAG).
- **Background references:** 2 pre-2020 papers ([3] BM25, [5] Reciprocal Rank Fusion), cited because ChronoLegal implements these methods directly. They are not counted among the 20.
- **Verification:** each title, author list, year, venue and DOI or stable URL was checked against one of:
  - the ACL Anthology record page;
  - the NeurIPS proceedings record page;
  - the publisher's DOI metadata in the Crossref API (used for ACM, Springer, Oxford University Press and Wiley, whose pages blocked automated access).
  Abstracts were read on the record page or on arXiv.
- **Scope of claims:** findings in the chapters are restricted to what the abstracts state, except where a note below says otherwise. A limitation is attributed to the authors only when they report it; otherwise the text phrases it as an observation for this project.

| # | Year | Authors | Title | Venue | Peer-reviewed | Identifier / URL |
|---|---|---|---|---|---|---|
| [1] | 2024 | N. Pipitone and G. Houir Alami | LegalBench-RAG: A Benchmark for Retrieval-Augmented Generation in the Legal Domain | arXiv preprint arXiv:2408.10343, 2024 (preprint, not peer-reviewed at the time of writing) | No (preprint) | https://arxiv.org/abs/2408.10343 |
| [2] | 2020 | P. Lewis, E. Perez, A. Piktus, F. Petroni, V. Karpukhin, N. Goyal, H. Küttler, M. Lewis, W.-t. Yih, T. Rocktäschel, S. Riedel, and D. Kiela | Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks | in Advances in Neural Information Processing Systems 33 (NeurIPS 2020), 2020 | Yes | https://proceedings.neurips.cc/paper/2020/hash/6b493230205f780e1bc26945df7481e5-Abstract.html (arXiv: https://arxiv.org/abs/2005.11401) |
| [3] | 2009 | S. Robertson and H. Zaragoza | The Probabilistic Relevance Framework: BM25 and Beyond (background) | Foundations and Trends in Information Retrieval, 2009 | Yes | https://doi.org/10.1561/1500000019 |
| [4] | 2020 | I. Chalkidis, M. Fergadiotis, P. Malakasiotis, N. Aletras, and I. Androutsopoulos | LEGAL-BERT: The Muppets straight out of Law School | in Findings of the Association for Computational Linguistics: EMNLP 2020, 2020, pp. 2898–2904 | Yes | https://aclanthology.org/2020.findings-emnlp.261/ |
| [5] | 2009 | G. V. Cormack, C. L. A. Clarke, and S. Büttcher | Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods (background) | in Proc. 32nd Int. ACM SIGIR Conf. Research and Development in Information Retrieval (SIGIR), 2009, pp. 758–759 | Yes | https://doi.org/10.1145/1571941.1572114 |
| [6] | 2022 | P. Kalamkar, A. Tiwari, A. Agarwal, S. Karn, S. Gupta, V. Raghavan, and A. Modi | Corpus for Automatic Structuring of Legal Documents | in Proc. 13th Language Resources and Evaluation Conf. (LREC), Marseille, France, 2022, pp. 4420–4429 | Yes | https://aclanthology.org/2022.lrec-1.470/ |
| [7] | 2021 | V. Malik, R. Sanjay, S. K. Nigam, K. Ghosh, S. K. Guha, A. Bhattacharya, and A. Modi | ILDC for CJPE: Indian Legal Documents Corpus for Court Judgment Prediction and Explanation | in Proc. 59th Annu. Meeting Assoc. Computational Linguistics and 11th Int. Joint Conf. Natural Language Processing (ACL-IJCNLP), vol. 1, 2021, pp. 4046–4062 | Yes | https://aclanthology.org/2021.acl-long.313/ |
| [8] | 2021 | N. Thakur, N. Reimers, A. Rücklé, A. Srivastava, and I. Gurevych | BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models | in Proc. Neural Information Processing Systems Track on Datasets and Benchmarks (NeurIPS Datasets and Benchmarks), vol. 1, 2021 | Yes | https://datasets-benchmarks-proceedings.neurips.cc/paper/2021/hash/65b9eea6e1cc6bb9f0cd2a47751a186f-Abstract-round2.html |
| [9] | 2020 | V. Karpukhin, B. Oguz, S. Min, P. Lewis, L. Wu, S. Edunov, D. Chen, and W.-t. Yih | Dense Passage Retrieval for Open-Domain Question Answering | in Proc. 2020 Conf. Empirical Methods in Natural Language Processing (EMNLP), 2020, pp. 6769–6781 | Yes | https://aclanthology.org/2020.emnlp-main.550/ |
| [10] | 2020 | R. Nogueira, Z. Jiang, R. Pradeep, and J. Lin | Document Ranking with a Pretrained Sequence-to-Sequence Model | in Findings of the Association for Computational Linguistics: EMNLP 2020, 2020, pp. 708–718 | Yes | https://aclanthology.org/2020.findings-emnlp.63/ |
| [11] | 2023 | S. Paul, A. Mandal, P. Goyal, and S. Ghosh | Pre-trained Language Models for the Legal Domain: A Case Study on Indian Law | in Proc. 19th Int. Conf. Artificial Intelligence and Law (ICAIL), 2023, pp. 187–196 | Yes | https://doi.org/10.1145/3594536.3595165 (arXiv: https://arxiv.org/abs/2209.06049) |
| [12] | 2024 | M. Dahl, V. Magesh, M. Suzgun, and D. E. Ho | Large Legal Fictions: Profiling Legal Hallucinations in Large Language Models | Journal of Legal Analysis, vol. 16, no. 1, pp. 64–93, 2024 | Yes | https://doi.org/10.1093/jla/laae003 (arXiv: https://arxiv.org/abs/2401.01301) |
| [13] | 2025 | V. Magesh, F. Surani, M. Dahl, M. Suzgun, C. D. Manning, and D. E. Ho | Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools | Journal of Empirical Legal Studies, vol. 22, no. 2, pp. 216–242, 2025 | Yes | https://doi.org/10.1111/jels.12413 (arXiv: https://arxiv.org/abs/2405.20362) |
| [14] | 2023 | A. Joshi, A. Sharma, S. K. Tanikella, and A. Modi | U-CREAT: Unsupervised Case Retrieval using Events extrAcTion | in Proc. 61st Annu. Meeting Assoc. Computational Linguistics (ACL), vol. 1, 2023, pp. 13899–13915 | Yes | https://aclanthology.org/2023.acl-long.777/ |
| [15] | 2024 | S. Bruch, S. Gai, and A. Ingber | An Analysis of Fusion Functions for Hybrid Retrieval | ACM Trans. Information Systems, vol. 42, no. 1, pp. 1–35, 2024 (published online 2023) | Yes | https://doi.org/10.1145/3596512 (arXiv: https://arxiv.org/abs/2210.11934) |
| [16] | 2023 | X. Ma, Y. Gong, P. He, H. Zhao, and N. Duan | Query Rewriting in Retrieval-Augmented Large Language Models | in Proc. 2023 Conf. Empirical Methods in Natural Language Processing (EMNLP), 2023, pp. 5303–5315 | Yes | https://aclanthology.org/2023.emnlp-main.322/ |
| [17] | 2023 | L. Gao, X. Ma, J. Lin, and J. Callan | Precise Zero-Shot Dense Retrieval without Relevance Labels | in Proc. 61st Annu. Meeting Assoc. Computational Linguistics (ACL), vol. 1, 2023, pp. 1762–1777 | Yes | https://aclanthology.org/2023.acl-long.99/ |
| [18] | 2020 | O. Khattab and M. Zaharia | ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT | in Proc. 43rd Int. ACM SIGIR Conf. Research and Development in Information Retrieval (SIGIR), 2020, pp. 39–48 | Yes | https://doi.org/10.1145/3397271.3401075 (arXiv: https://arxiv.org/abs/2004.12832) |
| [19] | 2020 | W. Wang, F. Wei, L. Dong, H. Bao, N. Yang, and M. Zhou | MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers | in Advances in Neural Information Processing Systems 33 (NeurIPS 2020), 2020 | Yes | https://proceedings.neurips.cc/paper/2020/hash/3f5ee243547dee91fbd053c1c4a845aa-Abstract.html |
| [20] | 2024 | N. Wiratunga, R. Abeyratne, L. Jayawardena, K. Martin, S. Massie, I. Nkisi-Orji, R. Weerasinghe, A. Liret, and B. Fleisch | CBR-RAG: Case-Based Reasoning for Retrieval Augmented Generation in LLMs for Legal Question Answering | in Case-Based Reasoning Research and Development (ICCBR 2024), Lecture Notes in Computer Science, Springer, 2024, pp. 445–460 | Yes | https://doi.org/10.1007/978-3-031-63646-2_29 (arXiv: https://arxiv.org/abs/2404.04302) |
| [21] | 2023 | T. Gao, H. Yen, J. Yu, and D. Chen | Enabling Large Language Models to Generate Text with Citations | in Proc. 2023 Conf. Empirical Methods in Natural Language Processing (EMNLP), 2023, pp. 6465–6488 | Yes | https://aclanthology.org/2023.emnlp-main.398/ |
| [22] | 2024 | S. Es, J. James, L. Espinosa Anke, and S. Schockaert | RAGAs: Automated Evaluation of Retrieval Augmented Generation | in Proc. 18th Conf. European Chapter of the Assoc. Computational Linguistics: System Demonstrations (EACL), St. Julians, Malta, 2024, pp. 150–158 | Yes | https://aclanthology.org/2024.eacl-demo.16/ |

## How each entry was verified

- **[1] LBRAG:** arXiv abstract page (title, authors, submission date, abstract). Note: PREPRINT. arXiv only, no peer-reviewed version found during verification. Marked as a preprint in the text, Table 2.1 and the reference list.
- **[2] RAG:** NeurIPS proceedings record page (title, authors, venue, abstract).
- **[3] BM25:** Crossref API record for the DOI. Note: Background reference (2009), not counted among the 20 reviewed papers. Crossref confirms the title, authors and DOI; the volume and issue fields were ambiguous in the record and are omitted from the citation.
- **[4] LEGALBERT:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract). Note: Abstract says only 'domain-specific corpora'. The description of the pre-training data (English legislation, court cases and contracts from EU, UK and US sources) comes from the paper body and was not re-checked against the PDF in this session.
- **[5] RRF:** Crossref API record for the DOI. Note: Background reference (2009), not counted among the 20 reviewed papers.
- **[6] RR:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).
- **[7] ILDC:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).
- **[8] BEIR:** NeurIPS proceedings record page (title, authors, venue, abstract).
- **[9] DPR:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).
- **[10] MONOT5:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract). Note: The abstract does not use the name 'monoT5'; the chapter does not use it either.
- **[11] INLEGALBERT:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: The abstract does not give model names or corpus size; the chapter therefore does not state them.
- **[12] FICTIONS:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: Journal of Legal Analysis 16(1), 2024, pp. 64-93 (Crossref).
- **[13] HALLFREE:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: Published in the Journal of Empirical Legal Studies 22(2), 2025 (Crossref). The arXiv preprint dates from May 2024.
- **[14] UCREAT:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).
- **[15] FUSION:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: Crossref gives the print issue as January 2024 (vol. 42, no. 1); the article was first published online in 2023. Cited as 2024.
- **[16] QRW:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract). Note: Exact title is 'Query Rewriting **in** Retrieval-Augmented Large Language Models' (not 'for').
- **[17] HYDE:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).
- **[18] COLBERT:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: ACM page blocked automated access (HTTP 403), so it was verified through Crossref and the arXiv abstract.
- **[19] MINILM:** NeurIPS proceedings record page (title, authors, venue, abstract).
- **[20] CBRRAG:** Crossref API record for the DOI (publisher-registered title, authors, venue, volume/issue/pages, date); abstract read on arXiv. Note: Crossref confirms the Springer chapter in 'Case-Based Reasoning Research and Development' (LNCS), pp. 445-460. The LNCS volume number was not verified and is omitted.
- **[21] ALCE:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract). Note: Abstract names ELI5 only; ASQA and QAMPARI (Table 2.1) come from the paper body and were not re-checked against the PDF in this session.
- **[22] RAGAS:** ACL Anthology record page (title, authors, venue, pages, DOI, abstract).

## Unresolved details

- **[20] CBR-RAG:** the LNCS volume number was not verified and is left out.
- **[4] LEGAL-BERT and [21] ALCE:** a few dataset details come from the paper bodies (see the notes above). Check them against the PDFs if an examiner asks.
- **[1] LegalBench-RAG:** a preprint. If a peer-reviewed version is published before submission, update the reference.
