# Real-paper test fixtures

25 published papers, each in its own folder, used by `tests/test_papers.py`:

- `original.pdf` is the published paper, unchanged. The checker must find exactly the genuine problems listed in `case.json` (for most papers, none).
- `manuscript.docx`, `.tex` or `.md` is a version derived from the original's text with 10–14 planted problems. These are listed in [CHANGES.md](CHANGES.md) and, with the expected results, in `case.json`.

The fixtures are frozen, so the tests need neither the source folder nor the network. Live verification of the planted entries runs only with `LITCHECK_LIVE=1`. `build_fixtures.py` rebuilds everything from a folder holding the PDFs; it is not needed to run the tests.

## Licences and attribution

Every paper below is published under the [Creative Commons Attribution 4.0 International licence (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/): journal and CEUR papers under their own licence notice, ACL Anthology papers under the Anthology's licence (CC BY 4.0 for material published from 2016 on, https://aclanthology.org/faq/copyright/). The original PDFs are redistributed unchanged.
The manuscripts are adaptations: the text was re-extracted from the PDF (layout, figures and tables dropped), and the citations and references were changed on purpose, with deliberate errors, as listed in CHANGES.md.
They are test material, not the authors' versions, and must not be cited. Cite the originals.

| Folder | Work | Licence |
|---|---|---|
| `bear24` | Bear, E., Chen, X., Verratti Souto, D., Ribeiro-Flucht, L., Rudzewitz, B., & Meurers, D. (2024). Designing a task-based conversational agent for EFL in German schools: Student needs, actions, and perceptions. *System, 126, 103460*. https://doi.org/10.1016/j.system.2024.103460 | CC BY 4.0 |
| `beukman25` | Beukman, M., Rudzewitz, B., Verratti Souto, D., Zhu, M., & Chen, X. (2025). Developing an AI-Powered System that Promotes Interactive Learning and Engagement. *Springer (chapter)*. https://doi.org/10.1007/978-3-031-94002-6_6 | CC BY 4.0 |
| `charalampidis25` | Charalampidis, I., & Chen, X. (2025). Leveraging the Intuitions of Lay People on Linguistic Complexity for Automatic Sentence Readability Assessment. *CEUR Workshop Proceedings*. | CC BY 4.0 |
| `chen21brm` | Chen, X., Alexopoulou, T., & Tsimpli, I. (2021). Automatic extraction of subordinate clauses and its application in second language acquisition research. *Behavior Research Methods, 53, 803–817*. https://doi.org/10.3758/s13428-020-01456-7 | CC BY 4.0 |
| `chen16ctap` | Chen, X., & Meurers, D. (2016). CTAP: A Web-Based Tool Supporting Automatic Complexity Analysis. *Proceedings of the Workshop on Computational Linguistics for Linguistic Complexity (CL4LC), 113–119*. | CC BY 4.0 |
| `chen17nlp4call` | Chen, X., & Meurers, D. (2017). Challenging Learners in Their Individual Zone of Proximal Development Using Pedagogic Developmental Benchmarks of Syntactic Complexity. *Proceedings of the Joint 6th Workshop on NLP for CALL and 2nd Workshop on NLP for Research on Language Acquisition at NoDaLiDa 2017, 8–17*. | CC BY 4.0 |
| `futterer23` | Fütterer, T., Fischer, C., Alekseeva, A., Chen, X., Tate, T., Warschauer, M., & Gerjets, P. (2023). ChatGPT in education: global reactions to AI innovations. *Scientific Reports, 13, 15310*. https://doi.org/10.1038/s41598-023-42227-6 | CC BY 4.0 |
| `gaillat26` | Gaillat, T., Chen, X., & Sagirov, N. (2026). Using LLMs for feature extraction: the case of language functions with deixis. *Proceedings of NLP4CALL 2026, 119–129*. | CC BY 4.0 |
| `kim24rmal` | Kim, K. M., Chen, X., & Liu, X. (2024). Accuracy scoring of elicited imitation: A tutorial of automating speech data with commercial NLP support. *Research Methods in Applied Linguistics, 3, 100127*. https://doi.org/10.1016/j.rmal.2024.100127 | CC BY 4.0 |
| `kim24ssla` | Kim, K. M., Liu, X., Isbell, D. R., & Chen, X. (2024). A comparison of lab- and web-based elicited imitation: Insights from explicit-implicit L2 grammar knowledge and L2 proficiency. *Studies in Second Language Acquisition, 46, 946–967*. https://doi.org/10.1017/S0272263124000214 | CC BY 4.0 |
| `lee24nlp4call` | Lee, M., Rudzewitz, B., & Chen, X. (2024). Developing a Pedagogically Oriented Interactive Reading Tool with Teachers in the Loop. *Proceedings of NLP4CALL 2024*. | CC BY 4.0 |
| `lee26dib` | Lee, M., Rudzewitz, B., Ye, Y., Huang, L., Chu, Y., Zhou, X., & Chen, X. (2026). Triangulating multimodal data: Data of interaction logs, learning achievement, and motivation of L2 learners in a computer-assisted language learning environment. *Data in Brief, 64, 112426*. https://doi.org/10.1016/j.dib.2025.112426 | CC BY 4.0 |
| `lee26lid` | Lee, M., Rudzewitz, B., von Keyserlingk, L., Huang, L., Zhou, X., Kuang, X., Ye, Y., Meurers, D., & Chen, X. (2026). Learning in action: Exploring engagement of L2 learners using multi-source data in online learning. *Learning and Individual Differences, 128, 102914*. https://doi.org/10.1016/j.lindif.2026.102914 | CC BY 4.0 |
| `ludewig23` | Ludewig, U., Alscher, P., Chen, X., & McElvany, N. (2023). What makes domain knowledge difficult? Word usage frequency from SUBTLEX and dlexDB explains knowledge item difficulty. *Behavior Research Methods, 55, 2621–2637*. https://doi.org/10.3758/s13428-022-01918-0 | CC BY 4.0 |
| `lober24` | Löber, S., Rudzewitz, B., Verratti Souto, D., Ribeiro-Flucht, L., & Chen, X. (2024). Developing a Web-Based Intelligent Language Assessment Platform Powered by Natural Language Processing Technologies. *Proceedings of NLP4CALL 2024*. | CC BY 4.0 |
| `ruiz19` | Ruiz, S., Chen, X., Rebuschat, P., & Meurers, D. (2019). Measuring individual differences in cognitive abilities in the lab and on the web. *PLOS ONE, 14(12), e0226217*. https://doi.org/10.1371/journal.pone.0226217 | CC BY 4.0 |
| `sagirov26` | Sagirov, N., & Chen, X. (2026). POLKE: A system for comprehensively annotating pedagogically-oriented grammatical structure use in language production. *Research Methods in Applied Linguistics, 5, 100336*. https://doi.org/10.1016/j.rmal.2026.100336 | CC BY 4.0 |
| `verratti25` | Verratti-Souto, D., Sagirov, N., & Chen, X. (2025). NLP-powered quantitative verification of the English Grammar Profile's structure-level assignment. *Annual Review of Applied Linguistics, 45, 109–130*. https://doi.org/10.1017/S0267190525100093 | CC BY 4.0 |
| `weiss21` | Weiss, Z., Chen, X., & Meurers, D. (2021). Using Broad Linguistic Complexity Modeling for Cross-Lingual Readability Assessment. *Proceedings of NLP4CALL 2021*. | CC BY 4.0 |
| `ribeiro24bea` | Ribeiro-Flucht, L., Chen, X., & Meurers, D. (2024). Explainable AI in Language Learning: Linking Empirical Evidence and Theoretical Concepts in Proficiency and Readability Modeling of Portuguese. *Proceedings of the 19th Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2024), 199–209*. | CC BY 4.0 (ACL Anthology) |
| `ribeiro25bea` | Ribeiro-Flucht, L., Chen, X., & Meurers, D. (2025). A Framework for Proficiency-Aligned Grammar Practice in LLM-Based Dialogue Systems. *Proceedings of the 20th Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2025), 978–987*. | CC BY 4.0 (ACL Anthology) |
| `ribeiro26bea` | Ribeiro-Flucht, L., Huang, L., & Chen, X. (2026). From Dialogue to Learner Modeling: Identifying Candidate Signals of Productive Use in LLM-Based Grammar Practice. *Proceedings of the 21st Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2026)*. | CC BY 4.0 (ACL Anthology) |
| `lober26bea` | Löber, S., Rudzewitz, B., Chu, Y., He, M., Liu, S., Ye, Y., & Chen, X. (2026). Using LLMs for Item Creation: Validating the Potential of Automatically Generated Sentence Repetition Test Items for Language Assessment. *Proceedings of the 21st Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2026)*. | CC BY 4.0 (ACL Anthology) |
| `chen26bea` | Chen, X. (2026). How AI (and I) won the shared task: Vibe and agentic coding solutions for practical machine learning problems. *Proceedings of the 21st Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2026)*. | CC BY 4.0 (ACL Anthology) |
| `chen16bea` | Chen, X., & Meurers, D. (2016). Characterizing Text Difficulty with Word Frequencies. *Proceedings of the 11th Workshop on Innovative Use of NLP for Building Educational Applications (BEA 2016), 84–94*. https://doi.org/10.18653/v1/W16-0509 | CC BY 4.0 (ACL Anthology) |

ACL Anthology papers published before 2016 are under CC BY-NC-SA 3.0, which does not allow commercial reuse; none are included. Papers by the same authors that are under CC BY-NC, BY-NC-ND or publisher copyright are deliberately not included either.
