# Triangulating multimodal data: Data of interaction logs, learning achievement, and motivation of L2 learners in a computer-assisted language learning environment

Data in Brief 64 (2026) 112426

Contents lists available at ScienceDirect

journal homepage: www.elsevier.com/locate/dib

Data Article

Data in Brief

Triangulating multimodal data: Data of interaction logs, learning achievement, and motivation of L2 learners in a computer-assisted language learning environment

Mihwa Lee a,b,∗, Björn Rudzewitz a,b, Yushan Ye c, Lanhua Huang c, Yuan Chu c, Xiaoer Zhou c, Xiaobin Chen a,b

a

Hector Research Institute of Education Sciences and Psychology, University of Tübingen, Walter-Simon-Straße 12, Tübingen, 72072, Germany b LEAD Graduate School & Research Network, University of Tübingen, Europastraße 6, Tübingen, 72072, Germany c School of Foreign Languages, Guangzhou City University of Technology, No.1 Xuefu Road, Huadu District, Guangzhou 510800, China

a r t i c l e

i n f o

Article history: Received 8 October 2025 Revised 19 December 2025 Accepted 22 December 2025 Available online 24 December 2025

Dataset link: Data of interaction logs, learning achievement, and motivation of L2 learners in a computer-assisted language learning environment (Original data)

Keywords: Digital trace data Learning analytics Computer-assisted language learning Motivation

∗

Corresponding author. E-mail address: mihwa.lee@uni-tuebingen.de (M. Lee).

a b s t r a c t

This dataset comprises detailed interaction log data from 201 learners engaged in second language (L2) English reading assignments with an intelligent computer-assisted language learning (ICALL) system over a six-week period. After preprocessing, a total of 116,168 clickstream data points were generated, capturing learners’ behaviours, such as navigation patterns and task engagement within the system. In addition to the interaction logs, the dataset includes learners’ L2 reading proﬁciency test scores collected before and after the learning period and self-reported measures of motivation toward the subject. These multimodal data provide valuable insights into how learners engage with online learning materials, how person-level factors such as motivation interact with digital

https://doi.org/10.1016/j.dib.2025.112426 2352-3409/© 2025 The Author(s). Published by Elsevier Inc. This is an open access article under the CC BY license (http://creativecommons.org/licenses/by/4.0/) reading behaviours, and how digital traces can be used to predict learning achievement. © 2025 The Author(s). Published by Elsevier Inc. This is an open access article under the CC BY license (http://creativecommons.org/licenses/by/4.0/) Speciﬁcations Table.

Subject Speciﬁc subject area Type of data

Social Sciences Interaction logs, test scores, and survey data collected in an ICALL system

Text (test and survey items) Raw Filtered Processed The dataset was collected online through an ICALL system ARES between November 2024 and January 2025. It consists of students’ detailed interaction logs, scores frompre- and post-tests, and responses to a motivation questionnaire from 201 undergraduate students. The system was implemented as part of the regular teaching and learning routine for a six-week period. During this time, teachers assigned at least two L2 reading assignments per class each week. The assignments were typically accompanied by a few reading comprehension questions in the form of multiple choice questions or/and short open-ended questions about the text. Submissions were evaluated by the corresponding teacher using the system. The pre-test for L2 English reading proﬁciency and the motivation questionnaire were administered before the learning period on the system, and the post-test after the learning period. University of Tübingen, Tübingen, Germany Repository name: OSF Data identiﬁcation number: 10.17605/OSF.IO/8Y3ZP Direct URL to data: https://osf.io/8y3zp/?view_only=118d77f5f62940df9561cb4e7a397522 Not applicable

Data collection

Data source location Data accessibility

Related research article

1. Value of the Data

• The dataset provides valuable insights into how students engage with digital L2 reading assignments and their navigational patterns within an ICALL system through interaction logs. This information can help educators and researchers understand students’ engagement and learning strategies enacted during the learning process, as well as develop instruction strategies based on individual engagement patterns and learning style preferences. • In addition to interaction logs, the data includes L2 English reading proﬁciency scores and self-reported measures of motivation. This set of data allows researchers to triangulate multimodal data to examine how behavioral factors and person-level factors (e.g., motivation) jointly inﬂuence learning outcomes. • Educational data mining (EDM) and Learning Analytics (LA) researchers can beneﬁt from this dataset by developing predictive models and proﬁles of learner performance, engagement, and motivation in digital language learning environments. • The dataset can also beneﬁt educators and learning system designers by supporting the development of adaptive learning interventions and personalized feedback mechanisms based on individual learning styles and the inﬂuence of person-level factors on learning engagement patterns.

2. Background

The rise of synchronous and asynchronous online learning offers new opportunities for both instructors and students, including access to learning resources, interactive multimedia, and collaborative learning experiences beyond time and location [1,2). A key advantage of online learning is that students’ behaviour can be tracked through digital trace data, unobtrusively capturing large-scale students’ interactions [3,4,14), without the drawbacks of subjective measures (e.g., surveys) or labor-intensive approaches (e.g., interviews). Trace data therefore serve as a valuable proxy for the time and effort students invest in learning activities [5,13]. Such trace data can be linked with complementary measures, such as self-reports and performance assessments, to gain a more comprehensive understanding of learner engagement in learning and related constructs. For instance, how do psychological antecedents (e.g., motivation, learning beliefs) relate to speciﬁc learning behaviours? Which behaviours predict outcomes? How do behaviours mediate the effect of psychological factors on learning? Triangulating multiple data sources allows for richer insights, helping align behavioural traces with other constructs such as motivation and performance to inform instructional design and adaptive support [6, p. 2].

3. Data Description

The data presented in this article were collected from 201 foreign language (L2) learners engaged in digital L2 English reading assignments in an intelligent computer-assisted language learning (ICALL) environment. The participants were drawn from seven English as a foreign language (EFL) classes in a four-year bachelor program at a Chinese university and all students majored in English. The dataset consists of seven ﬁles containing learners’ interaction logs, responses and scores from pre- and post-tests of L2 English reading skills, and self-reported motivation toward the subject. Table 1 summarizes the description of the data contained in each ﬁle. In the following sections, we outline the details of each data.

Table 1 Summary of data contained in each ﬁle.

File name

Description

xapi_statement_student.xlsx pre_test_response.xlsx pre_test_score.xlsx post_test_response.xlsx post_test_score.xlsx pre_motivation_response.xlsx pre_motivation_score.xlsx

Logs of students’ interaction with the system Individual responses from the pre-test on L2 English reading proﬁciency Scores from the pre-test on L2 English reading proﬁciency Individual responses from the post-test on L2 English reading proﬁciency Scores from the post-test on L2 English reading proﬁciency Individual responses from the motivation questionnaire Scores of subscales from the motivation questionnaire

3.1. Interaction logs

The ﬁle “xapi_statement_student. xlsx” contains logs of students’ interactions with the system. After preprocessing, a total of 116,168 data points were recorded in the interaction logs. All user activities, such as button clicks, vocabulary lookups, reading comprehension question attempts, assignment submissions, and viewing of speciﬁc feedback messages, were logged using the Experience API (xAPI). xAPI[1] is a speciﬁcation designed to enable interoperability of This has been reported repeatedly [17].

https://xapi.com/.

Fig. 1. An example of a xAPI statement representing a learning activity.

learning experience data from diverse educational sources or applications. It provides a standard data model for recording students’ learning experiences and an API for sharing this data among systems for analysis. As shown in Fig. 1, each event in xAPI is captured as a statement in a standardized format: [actor] [verb] [object] [context]. In the example in Fig. 1, the xAPI states that “a user cz3l (actor) submitted (verb) an assignment (object) with an assignment ID 30 (context)”. Following this speciﬁcation, the ﬁle contains ﬁve columns including actor (a fourcharacter alphanumeric pseudonymized user ID, e.g., Q94J), verb (the action the actor enacts, e.g., logging-in, entering, pressing, opening), object (the object on the action is executed, e.g., an assignment page, a popup displayed on the screen, vocabulary in a reading text), context (additional information of the context where the action was taken, e.g., assignment ID, vocabulary ID), and timestamp (the time that the user’s action was sent to the server, e.g., 2024–11–10 12:29:13). The ﬁle was preprocessed to make the data analysable by formatting the raw xAPI statements (see the section EXPERIMENTAL DESIGN, MATERIALS AND METHODS for the data preprocessing steps). Table 2 lists the vocabulary used in the log statements following the xAPI speciﬁcation.

Table 2 List of the vocabulary used in interaction logs using the xAPI speciﬁcation.

Vocabulary

Description

Verb logged-in entered exited enrolled unenrolled pressed opened focused

A user logs in to the system A user enters a fragment (e.g., page) A user exits a fragment (e.g., page, popup) A user enrolls themselves in a class a teacher created A user unenrolls themselves from a class A user presses a button A user opens a fragment of a page (e.g., page, popup) A user focuses on a text input ﬁeld (e.g., open-ended reading comprehension question) A user submits an assignment

submitted Object page

Page (e.g., home page, assignment overview page, enrollment page, assignment text page) Assignment assigned in the enrolled class Button (e.g., submission button, exit button, feedback view button) Filtering function (e.g., assignment status, class) Class existing in the system Word in a reading text (e.g., “playwright” in a sentence “He was a renowned English playwright, poet, and actor.”) Grammatical construct associated with a word in a reading text Vocabulary explanation associated with a word in a reading text Popup (e.g., submission conﬁrmation popup, warning popup for empty answers) Text input ﬁeld (e.g., open-ended reading comprehension question) Response to the assignment reﬂection (e.g., diﬃculty and interestingness of a reading text) Evaluation of a submitted answer in an assignment (e.g., feedback, score)

assignment btn ﬁlter klass token

construct word-explanation dialog txtView response

evaluation Context fragment assignmntId textId btnDiscription txtViewDescription

Page name (e.g., assignment page, home page) ID of an assignment ID of a reading text Description of a button (e.g., button to ﬁnish an assignment) Description of a text input ﬁeld (e.g., question ID associated with a reading comprehension question) ID of a class Description of a popup (e.g., popup for alerting an empty answer) Access code for enrolling in a class (e.g., DH89) ID of a submission Type of a ﬁlter (e.g., assignment status, class) Value of the ﬁlter (e.g., assignment: not submitted yet, submitted, evaluated; class: Class A5, Class B1) Word in a reading text (e.g., “playwright” in a sentence “He was a renowned English playwright, poet, and actor.”) ID of a word in a reading text List of grammar construct IDs related to the word in a reading text ID of a grammar construct Level of a grammar construct in CEFR (e.g., A1, B2, C2) Type of a grammar construct (e.g., nouns after prepositions) Context of a word (e.g., He was a renowned English playwright, poet, and actor.) ID of a question Content of a question (e.g., what is the main message the author wanted to convey?) ID of an option of a multiple choice question Content of an option of a multiple choice question (e.g., b) ID of an evaluation to the submitted answer Content of an evaluation to the submitted answer (e.g., “Good job! You got it right!”) Whether an evaluation to the submitted answer was already read or not (“true” = evaluation was read, “false” = evaluation was not read yet) ID of an answer submitted by a student

klassId dialogDescription accessCode submissionId ﬁlterName ﬁlterValue

token

tokenId annotation constructId constructLevel constructType wordContext questionId questionsContent

mcOptionId mcOptionContent evaluationId evaluationContent

evaluationRead

answerId

(continued on next page) Table 2 (continued) Vocabulary Description Correctness of an answer submitted by a student (“true” = answer is correct, “false” = answer is incorrect) Content of an answer submitted by a student Student’s own score on an assignment (e.g., 75 %) Average class score of an assignment (e.g., 80 %) Type of a response (e.g., test, questionnaire) Type of a question of an assignment reﬂection (e.g., diﬃculty and interestingness of a reading text) Value of an assignment reﬂection (e.g., 3 out of 5 in a 5-Likert scale) answerCorrect answerContent ownScore classScore responseType ratingName ratingValue 3.2. Pre- and post-tests There are four ﬁles containing data on pre- and post-tests: pre_test_response.xlsx, post_test_reponse.xlsx, pre_test_score.xlsx, and post_test_score.xlsx. The ﬁrst two ﬁles contain each learner’s individual responses to the questions of the tests while the last two ﬁles contain only each learner’s total test scores. The response ﬁles include ﬁve columns: user_id (a four-character alphanumeric pseudonymized user ID), prompt (test item, e.g., PreTestQ1), response (the answer the user selected, e.g., c), correct (correctness of the selected answer; “t” indicates a correct answer was selected and “f” means the selection was incorrect), and timestamp. The score ﬁles include two columns: user_id and score (total score of the test).

3.3. Motivation questionnaire

Two ﬁles contain data from the motivation questionnaire: pre_motivation_response.xlsx, pre_motivation_score.xlsx. Similar to the test ﬁles, the response ﬁle contains each learner’s individual responses of the questionnaire with four columns: user_id, prompt (questionnaire item, e.g., PreMotiQ1), response (the scale the user selected on a 7-likert scale, e.g., 4), and timestamp. The score ﬁle contains each learner’s total scores of each subscale of the questionnaire with seven columns: user_id, intrinsic_goal_orientation, extrinsic_goal_orientation, task_value, control_learning_beliefs, self_eﬃcacy, and test_anxiety.

4. Experimental Design, Materials and Methods

4.1. Procedure

The data were collected between November 2024 and January 2025 involving seven EFL classes in a four-year bachelor program at a Chinese university. All the students majored in English. Students provided informed consent for participation in the study and the scientiﬁc use of their data. After removing data for which no consent was given by the students or users that had no activity recorded in the system, the ﬁnal sample consisted of 201 students in the ﬁrst, second, and third years of the program. The study was conducted entirely online using an ICALL system called Annotated Reading Enhancement System (ARES, see the next section and Lee et al. [7] for details). At the beginning of the study, teachers and students were introduced to how to use the system. The system was implemented as part of the regular teaching and learning routine for a period of six weeks. In order to maximize the ecological validity, we did not restrict how students or teachers used the system. The only requirement was that teachers assign at least two reading assignments per week per class. The assignments were typically accompanied by a few reading comprehension questions in the form of multiple choice questions or/and short open-ended questions about the text (see Fig. 2). Students had the ﬂexibility to work on Fig. 2. Reading interface of the ARES system.

Table 3 Descriptive statistics of assignments per student.

No. of assignments assigned Proportion of assignments completed ( %) Time-on-assignment (min.)∗

∗

M

SD

10.57 79.28 4116.93

1.64 0.24 8801.32

Note. We detected outliers in the time-on-assignment measure. Close examination revealed that these instances were likely caused by students’ unintended behavior, such as system errors and off-task behavior. We treated these outliers with winsorization  with a trim quantile of 0.10 (i.e., observations below and above than the ﬁfth and 95th percentiles are replaced by values at the ﬁfth and 95th percentiles respectively).

and submit the assignments at their own pace before the deadlines and were not required to answer all comprehension questions to submit an assignment. Submissions were evaluated by the corresponding teacher using the system. In the ﬁrst three weeks, students worked on texts at the A2 level, and in weeks four to six on texts at the B1 level. Descriptive statistics of assignments per student (number of assignments assigned, proportion of assignment completed, and time spent per assignment) are shown in Table 3. Before and after the learning period, a proﬁciency test measuring learners’ L2 English reading proﬁciency was administered in the system. A questionnaire measuring learners’ motivation toward L2 reading was administered before the learning period. Descriptive statistics of the tests and questionnaire are shown in Table 4.

Table 4 Descriptive statistics of the pre-/post-tests and motivation questionnaire.

N

M

SD

Tests Pre-test Post-test Gain score Questionnaire Intrinsic goal orientation Extrinsic goal orientation Task value Control of learning beliefs Self-eﬃcacy Test anxiety

4.93 5.41 0.70

2.53 3.14 3.02

18.89 15.01 29.22 19.40 22.51 18.84

5.71 4.08 8.35 5.19 7.25 5.72

Cronbach’s α

Min

Max

0.00 0.00 −7.00

11.00 11.00 9.00

0.65 0.79 -

4.00 3.00 6.00 4.00 5.00 4.00

28.00 21.00 42.00 28.00 35.00 28.00

0.92 0.86 0.95 0.88 0.95 0.90

Note. Both pre- and post-test scores ranged between 0 and 11 points. The gain score was calculated as the difference between the pre-test score and post-test score. Each item of the questionnaire was rated on a 7-point Likert scale ranging from one (completely disagree) to seven (completely agree).

Fig. 3. Explanations of a clicked grammar construct and vocabulary.

4.2. ICALL system “ARES”

The study was conducted using ARES, a web-based ICALL system to be used by teachers and students for L2 English reading exercises. ARES is a pedagogically grounded ICALL system aiming at enhancing L2 reading abilities to be used by teachers and students in formal education settings. By leveraging current language technologies including an in-house Natural Language Processing (NLP) tool and the generative AI tool (ChatGPT[2]), the system equips teachers with a tool that facilitates the easy creation and evaluation of reading activities while offering students interactive and individualized learning support. Speciﬁcally, for students, it offers automatic grammar and vocabulary explanations and usage examples that can be consulted as needed by clicking the word during the reading process. As shown in Figs. 3, the system provides students with automatically generated in-context vocabulary and grammar support through annotation panels during text reading. For teachers, the system partially automates the creation of reading comprehension questions and feedback for each student’s responses using the generative AI. This Comparable effects were reported for adaptive reading dashboards [15].

https://chatgpt.com/.

Fig. 4. An example of raw pseudonymized interaction logs.

signiﬁcantly reduces the workload associated with manual grading and feedback generation, allowing them to focus on more communicative activities during the class. All user interactions with the system such as button clicks, vocabulary lookups, reading comprehension question attempts, and assignment submissions are recorded as interaction logs using xAPI and stored in a Learning Record Store (LRS). More details of the design principles and architectural setup of the system can be found in Lee et al. [7] and Lee [9].

4.3. Materials

Students’ L2 English reading proﬁciency was assessed before and after the learning period using a passage selected from a TOEFL-iBT sample test[3, p. 96] on the system, comprising 12 multiplechoice items, each with a single correct answer. A full list of test items is provided in the Supplementary material. Following item and scale analysis using Item Response Theory (IRT) [10], one item was excluded from due to poor psychometric properties, resulting in a ﬁnal set of 11 items. We computed a sum score for each student (one point per correctly completed item) for each test. Both pre- and post-test scores ranged from 0 to 11 points with acceptable to good internal consistency (see Table 4 for Cronbach’s α of each test). A gain score was calculated as the difference between the pre-test score and post-test score. A questionnaire assessing students’ motivation toward the subject was administered before the learning period on the system. The items were adapted from the short version of the Motivated Strategies for Learning Questionnaire (MSLQ) by Wang et al. [11], which was originally based on the widely used MSLQ by Pintrich et al. [12] and subsequently adapted and validated to ensure cultural and contextual appropriateness for Chinese students. A full list of questionnaire items is provided in the Supplementary material. The questionnaire comprised subscales, namely intrinsic goal orientation, extrinsic goal orientation, task value, control of learning beliefs, selfeﬃcacy, and test anxiety. Each item was rated on a 7-point Likert scale ranging from one (completely disagree) to seven (completely agree). The subscales of the questionnaire showed good internal consistency (see Table 4 for Cronbach’s α of each subscale of the questionnaire).

4.4. Data pre-processing

Students’ behavioural data were initially collected as raw unformatted xAPI statements in a JSON format from the LRS (see Fig. 4; the pseudonymized raw xAPI statements are stored in the payload column). These raw statements required transformation into an analysable format. In addition, the dataset contained records from users who were not part of the target sample (e.g., test users, inactive users). To ensure data quality, we implemented a three-step preprocessing procedure in Python. First, we applied pseudonymization by replacing identiﬁable information with pseudonymized codes to protect student privacy. Second, the raw JSON-formatted xAPI statements were transformed into a structured tabular format by extracting key components,

https://www.ets.org/pdfs/toeﬂ/toeﬂ-ibt-free-practice-test.pdf.

Fig. 5. An example of pre-processed pseudonymized interaction logs.

such as actor, verb, object, context, and timestamp, and placing them into separate columns for ease of query and analysis. An example of raw interaction logs is provided in Fig. 4, alongside its corresponding cleaned tabular entries in Fig. 5. Finally, we removed data from users who (1) did not provide consent for scientiﬁc use, (2) had no active log records in the system, (3) had log records but no assignment submissions, or (4) were included only for testing purposes by the researchers. In the end, the cleaned preprocessed ﬁle contained only xAPI statements converted into a structured tabular format and records from consented, active students who had submitted assignments, ensuring the dataset is both analysable and representative of the target sample. For transparency and reproductivity, the raw pseudonymized data, preprocessed data, and scripts used for the data preprocessing are provided in the data repository.

Potential and Outlook

The dataset presented in this article includes detailed interaction logs, L2 English reading proﬁciency scores, and self-reported motivation measures. This combination of behavioral and person-level data enables researchers to triangulate multimodel data to examine how factors such as motivation, engagement, and reading proﬁciency jointly inﬂuence learning processes and outcomes. For example, researchers could investigate whether highly motivated learners exhibit more eﬃcient navigation strategies, whether students with higher initial proﬁciency spend less time on less complex tasks, or how ﬂuctuations in engagement across sessions relate to initial motivation levels in and subsequent learning gains. Furthermore, educators, instructional designers, and learning-system developers may leverage these insights to create adaptive learning interventions and personalized feedback mechanisms. For instance, designers could tailor support based on a learner’s motivation level and engagement patterns across sessions or trigger adaptive scaffolding when behavioral indicators suggest disengagement or diﬃculty with speciﬁc tasks.

Limitations

While this dataset offers rich multimodal information on learners’ online reading engagement, several limitations should be noted. First, the sample is limited to 201 English majors from a single Chinese university, which may restrict the generalizability of ﬁndings. Future research could address this limitation by collecting comparable datasets from learners in other disciplines, institutions, and cultural contexts, thereby enhancing external validity. Second, although the dataset contains detailed clickstream logs, test scores, and self-reported motivation, other relevant constructs such as affective states were not captured. Collecting additional learner characteristics and affective measures in future work would provide a more comprehensive view of learning processes. Finally, the dataset excludes certain contextual details (e.g., teacher practices), which may constrain analyses of social or instructional inﬂuences. Future datasets could incorporate such contextual variables to enable richer multilevel analyses.

Prior to the data collection, an ethics approval was granted by an ethics committee of University of Tübingen. The participants provided informed consent for the study participation and use of data for research purposes (see the Supplementary material for the original and English translation of the informed consent). Participants who did not consent were not included in the dataset.

CRediT Author Statement

Mihwa Lee: Writing – original draft, Project administration, Formal analysis, Data curation, Conceptualization, Methodology, Software, Funding acquisition. Björn Rudzewitz: Writing – review & editing, Project administration, Conceptualization, Methodology, Software, Funding acquisition. Yushan Ye, Lanhua Huang, Yuan Chu, and Xiaoer Zhou: Project administration, Methodology. Xiaobin Chen: Writing – review & editing, Project administration, Conceptualization, Methodology, Software, Funding acquisition, Supervision.

Data of interaction logs, learning achievement, and motivation of L2 learners in a computerassisted language learning environment (Original data) (OSF).

We thank other English teachers at Guanzhou City University of Technology, Mengyuan He, Xini Kuang, Liu Shiqin, for assistance with data collection. This work was supported by the LEAD Graduate School & Research Network Intramural Funding.

The authors declare that they have no known competing ﬁnancial interests or personal relationships that could have appeared to inﬂuence the work reported in this paper.

doi:10.1016/j.dib.2025.112426.

## References

[1] M. Escueta, V. Quan, A.J. Nickow, & P. Oreopoulos, (2017). Education Technology: An Evidence-Based Review. Unpublished manuscript.

[2] C. Greenhow, C.R. Graham, M.J. Koehler, Foundations of online learning: challenges and opportunities, Educ. Psychol. 57 (3) (2022) 131–147, doi:10.1080/00461520.2022.2090364.

[3] D. Gašević, S. Dawson, G. Siemens, Let’s not forget: learning analytics are about learning, Tech Trends 59 (2015) 64–71, doi:10.1007/s11528-014-0822-x.

[4] P. Long, G. Siemens, Penetrating the fog: analytics in learning and education, EDUCAUSE Review 46 (5) (2011) 31–40 Retrieved from https://er.educause.edu/-/media/ﬁles/article-downloads/erm1151.pdfReturn .

[5] Y. Ma, K. Cain, A. Ushakova, Application of cluster analysis to identify different reader groups through their engagement with a digital reading supplement, Comput. Educ. 214 (2024) 105025, doi:10.1016/j.compedu.2024.105025.

[6] P.H. Winne, Leveraging big data to help each learner, Teach. Coll. Rec. 119 (3) (2017) 1–24, doi:10.1177/ 016146811711900305.

[7] M. Lee, B. Rudzewitz, X. Chen, Developing a pedagogically oriented interactive writing tool with teachers in the loops, in: Proceedings of the 13th Workshop on NLP for Computer-Assisted Language Learning (NLP4CALL), LiU Electronic Press, 2024, pp. 115–125, doi:10.3384/ecp211009.

[8] R. Wilcox, Introduction to Robust Estimation and Hypothesis Testing, Academic Press, 2011.

[9] M. Lee, Developing and evaluating an interactive reading tool with teachers in the loop: action research approach, in: Proceedings of the Doctoral Consortium of the 19th European Conference on Technology Enhanced Learning (ECTELDC 2024), CEUR, 2025, pp. 3–11.

[10] C. DeMars, Item Response Theory, Oxford University Press, 2010.

[11] F. Wang, C. Jiang, R.B. King, S.O. Leung, Motivated strategies for learning questionnaire (MSLQ): adaptation, validation, and development of a short form in the Chinese context for mathematics, Psychol. Sch. 60 (6) (2023) 2018– 2040, doi:10.1002/pits.22854.

[12] P.R. Pintrich, D.A.F. Smith, T. Garcia, W.J. McKeachie, A Manual for the use of the Motivated Strategies for Learning Questionnaire (MSLQ), University of Michigan, National Center for Research to Improve Post-secondary Teaching and Learning, 1991.

[14] R.S. Andersson, A. van Leeuwen, J. Janssen, R. Conijn, L. Kester, Supporting learners’ self-regulated learning in massive open online courses, Comput. Educ. 146 (2020) 103771, doi:10.1016/j.compedu.2019.103771.

[15] L. Abernathy, I. Quintero, Corpus-informed dashboards for syntactic development in EFL writing: A design-based study, International Journal of Adaptive Language Learning 12 (2019) 295–309.
