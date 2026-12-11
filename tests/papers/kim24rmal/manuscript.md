# Accuracy scoring of elicited imitation: A tutorial of automating speech data with commercial NLP support

Contents lists available at ScienceDirect

Research Methods in Applied Linguistics

journal homepage: www.elsevier.com/locate/rmal

Accuracy scoring of elicited imitation: A tutorial of automating speech data with commercial NLP support

Kathy Minhye Kim a,1, Xiaobin Chen b,*,1, Xiaoyi Liu c

a

Wheelock College of Education and Human Development, Boston University LEAD Graduate School and Research Network, University of Tübingen Graduate School of Education, Western New England University, Harvard University

b

c

A R T I C L E I N F O

A B S T R A C T

Keywords: Elicited imitation Natural language processing Automated accuracy scoring

This tutorial demonstrates how to automate the scoring of two oft-used English morphosyntactic forms, be-passive and third person singular -s, using commercial Natural Language Processing services. It focuses specifically on the context of elicited imitation (EI) tests drawing on previously web-collected EI data (Kim and Godfroid, 2023; Kim et al., 2024). We provide step-by-step in structions and example codes covering three key stages of data processing: (1) speech-to-text transcription, (2) identification of morphosyntactic structures, and (3) the scoring algorithm. This method can be applied to various form-based EI scoring schemes or other form-based automatic scoring tasks, enhancing the broader adoption and practical application of auto mated scoring in both research and educational settings. As one study put it, "complexity measures are only meaningful relative to the task" (Fleiss, 1971).

Introduction

Elicited imitation (EI) has a long, productive history in SLA as a means of measuring L2 global proficiency (Kostroimtina & Plonsky, 2022; Yan et al., 2016) and implicit or automatized explicit L2 knowledge (R. Ellis, 2005, p. 142; Erlam, 2006; Godfroid et al., 2021; Suzuki et al., 2023). Beyond research purposes, EI has also proven effective as a placement test (Yan et al., 2016) and proficiency assessment (Davis & Norris, 2021, p. 55). With its growing use in large-scale applications, methods for online testing and to automate scoring are being explored (Isbell et al., 2023; Kim et al., 2024). The adoption of automated scoring is particularly advantageous due to its ability to minimize variability that often occurs with human raters, as well as its suitability in situations where resources are limited. As part of this endeavor, this tutorial demonstrates how to automate the scoring of two English forms, be-passive and third person singular -s, using commercial Natural Language Processing (NLP) services in the context of elicited imitation tests widely used in SLA research.

What is automated scoring, and why use it?

Automated speech scoring is a computational method that involves NLP to analyze and score speech. Essentially, this process involves mapping a speech signal to a score, whereby the scoring scale is developed by human evaluators, which is then implemented as a scoring system. These scorings offer rapid and uniform assessments, ideal for research and testing settings, especially in large-scale

* Corresponding author. E-mail address: xiaobin.chen@uni-tuebingen.de (X. Chen). Co-first authors

https://doi.org/10.1016/j.rmal.2024.100127 Received 27 January 2024; Received in revised form 9 June 2024; Accepted 10 June 2024 Available online 2 July 2024 2772-7661/© 2024 The Author(s). Published by Elsevier Ltd. This is an open access article under the CC BY license (http://creativecommons.org/licenses/by/4.0/).

Fig. 1. Automated speech scoring procedure.

contexts. Most automated speech scoring involves five steps, beginning with the recorded response to an EI item from the test participant in the format of digitized sounds (Step 1). These digitized sounds are then transcribed through automated speech recognition (ASR), which converts speech into text (Step 2). The ASR process entails acoustic modeling (i.e., matching acoustic patterns of speech with a pre-existing database of speech patterns) and language modeling (i.e., predicting the sequence of words based on statistics of languages). Using the transcription, NLP preprocessing is performed (Step 3). This stage strips down text data to its most informative elements (meta-information about the language) so that the downstream algorithm can make use of this information for scoring in Step 4. Key NLP preprocessing includes tokenization, which breaks down text into words; lemmatization, which involves reducing words to their base or dictionary form (lemma); part-of-speech (POS) tagging, which identifies the part of speech for each word (e.g., noun, adjective). This preprocessing is important because the computer does not understand language the way humans do. The addition of metainformation about the language on top of the surface form allows the computer to make generalizable interpretations of the lan guage. Although the preprocessing we used in this tutorial (tokenization, lemmatization, POS-tagging) is done at the word level, NLP processing can also be done at higher levels, such as at the phrasal (trunking), sentence (parsing), or text (sentiment analysis) levels. Step 4 is evaluating and assigning scores based on a set of predefined rules or criteria, known as a rule-based scoring algorithm. These rules are defined based on expert knowledge and are applied uniformly across all inputs. This approach, which is what we demonstrate in this tutorial, is distinct from machine learning algorithms, which learn patterns from a set of training data. Step 5, the final step, is computing the final scores of the responses based on the calculation in the previous step. Fig. 1 depicts a summary of the five steps of ASR. These steps of adopting automated scoring bring several benefits to the table. Primarily, it ensures a level of objectivity and uniformity in scoring by eliminatingpotential variability among humanraters. Second, it increases scalability by reducing the time and cost associated with manual scoring, making it more applicable in scenarios with limited resources and large-scale research or placement testing. This tutorial forms a part of these ongoing endeavors, highlighting advancements in cross-disciplinary collaboration between computer science and SLA. In particular, we utilize elicited imitation (EI) tests widely used in SLA research to showcase automating the scoring of English forms using commercial NLP services.

EI scoring in SLA

In second language research, EI tasks are implemented to measure different proficiency constructs, including global or specific linguistic features (Yan et al., 2016). In the global proficiency approach, researchers are interested in the completion of one’s repe tition, prioritizing the preservation of meaning; that is, how well the meaning of the elicited sentences is understood and reproduced, even if minor grammatical or lexical errors are present (e.g., Isbell et al., 2023; Ortega et al., 2002). This approach typically uses ordinal scales to reflect the overall completion of the sentence in a participant’s response. For instance, in Isbell, Kim, and Chen (2023), a scale from 0 to 4 was employed. An item was scored as 0 if only one word was repeated or there was no repetition, 1 if the repetition included 40 % or less of the target sentence, 2 if the repetition was between 40 % and 70 %, up to 4 when a response was a perfect repetition. In contrast, specific linguistic proficiency takes the form-based approach that prioritizes the accurate production of specific grammatical constructs (e.g., Varga, 2011; R. Ellis, 2005; Erlam, 2006; Kim & Godfroid, 2023). Previous form-based EI scoring methods often employed binary scales (e.g., Varga, 2011; R. Ellis, 2005; Erlam, 2006, but also see West, 2013), assigning a score of either correct (1) or incorrect (0) solely based on the accuracy of the target feature (and not on meaning). Within this binary classi fication of accuracy, different cases can lead to a score of 0 or 1 for which the implementation of the NLP technique is effective. For instance, Erlam (2006) assigned a score of 1 for each repeated sentence not only where the target structure is correctly supplied but also when the target structure is correctly provided, irrespective of lexical accuracy. For instance, the following responseof a be-passive construct is scored correct: Stimulus: Children should not be allowed to stay out late with their friends. Response: Children should not be accepted to stay out late with their friends. A score of 0 is assigned when the target structure is avoided or incorrectly supplied. To capture the nuances of different levels of correct and incorrect responses, features such as lemmatization and part-of-speech tagging of each word are essential. The current study showcases this process; that is, the automation of form-based binary scoring, while also delineating various scenarios for Target structures with examples.

Target Structures

Examples

Be-passive

- Children should not be allowed to stay out late with their friends. - Some seats on planes are reserved for mothers with infants. - Technology plays an important role in language learning nowadays. - Regular exercise helps people maintain a normal weight.

Third person singular -s

Fig. 2. Creating a run configuration to run TranscribeFolder.

different types of responses and errors (see Scoring Algorithms for details).

Analysis tutorial

This tutorial draws on previously web-collected EI data (Kim & Godfroid, 2023; Kim et al., 2024) and analyzes the accuracy of two English morphosyntactic features: third-person singular -s and be-passive (see Table 1). We purposely selected these features as they are frequently used in spoken and written English and are often targeted in the English curriculum. We will showcase how the process of scoring, illustrated in Fig. 1, can be practically implemented using the Java programming language. At the end of the tutorial, we also demonstrate the interrater reliability of the human- and NLP-rated EI scores for validation purposes.

Step 0: program set-up

To inspect, run, and modify the tutorial code, we use an Integrated Development Environment (IDE) called Eclipse, which is among the most widely used and freely available IDEs for Java. Similar to the function of RStudio for R, Eclipse provides a workspace for customizable Java scripting. Although the tutorial can be written in other programming languages, we opt for Java given its acces sibility and widespread usage. For installation and instructions, visit Eclipse at https://www.eclipse.org/downloads/packages/ and select Eclipse IDE for Java Developers. Depending on the operating system used, installing Eclipse with your system’s package management system might also be possible.

Fig. 3. Setting the arguments in the “Arguments” tab Note. API key is blurred for protection purposes.

Fig. 4. Whisper-generated transcription.

Steps 1 & 2: using the whisper service for automatic speech recognition

Step-by-step tutorial Download the tutorial code from our GitHub repository at https://github.com/chxiaobin/ei-scoring. You may either clone the repository to your local machine with the Git source code management tool or download the code as a compressed Zip file by clicking the green “Code” button on the GitHub page. Unzip the code source file into a project folder and import the project into the Eclipse IDE. In Eclipse, go to “File” and select “Import”, and then choose “Existing Maven Project” in the import wizard window under the “Maven” category. Navigate to the folder where the source code is stored to import the project. Once the project code is successfully imported, first click the EI-Scoring project, and then the group.kibi.ei_scoring package, within the src/main/java folder. Under the package, click the Scoring scale description and example responses.

Be-passive Target sentence: Children should not be allowed to stay out late with their friends.

Scoring scale description

Case 1: Omits the stem (base verb form)

Case 2: Includes a correct stem (e.g., allow), but both the past participle and ‘be’ verb are missing

Case 3: Omits the be-verb; or the be-verb contains an error (e.g., seats is reserved); response contains the stem (e.g., allow) and the be-verb, but not the past participle Case 4: Contains the be-verb and past participle, but the stem is different or includes errors (e.g., spelling) Case 5: No linguistic errors

Third person singular -s Target sentence: Everyone loves to read comic books as a child.

Scoring scale description

Case 1: Omits the stem (base verb form) Case 2: Attaches -s on a different stem Case 3: No linguistic errors

Note. bolded scales represent the autoscoring demonstrated in this tutorial.

Example responses by score

Score 0: Children should stay out late with their friends. Score 0: Children should not allow to stay out late with their friends. Score 0: Children should not allowed to stay out late with their friends Score 1: Children should not be agreed to stay out late with their friends. Score 1: Children should not be allowed to stay out late with their friends.

Example responses by score

Score 0: Everyone hate to read comic books. Score 1: Everyone likes to read comic books as a child. Score 1: Everyone loves to read comic books as a child.

TranscribeFolder.java program in Eclipse’s Package Explorer. This program demonstrates how to transcribe all the audio files in a folder with a commercial ASR service, which implements Step 2 depicted in Fig. 1. Then go to the menu “Run/Run Configurations….” In the left pane of the Run Configurations window, double-click “Java Application” to create a new run configuration for running the TranscribeFolder.java program. Your “Run Configurations” window should look like the screenshot in Fig. 2. The TranscribeFolder.java program requires three arguments: the Application Programming Interface (API) key, the folder where the audio files are stored, and the folder where the transcription results are to be stored. An API key is typically required to authenticate the use of a commercial service in software development. In this tutorial, we used an API key from OpenAI to access their commercial Whisper service, a transcription service that has been proven effective in transcribing audio files (Bear et al., 2023). To obtain the API key, visit: https://platform.openai.com/api-keys. Once you set the run configurations for TranscribeFolder.java, you can set the ar guments in the “Arguments” tab. Format the three arguments in Program arguments by listing the three arguments with space in between (i.e., API key[space]folder to the stored audio files[space]folder to store the transcription) (see Fig. 3). After setting the arguments, click “Run" to start the program. An example of transcription results is shown in Fig. 4. For detailed interpretation of the Java commands, check out the online supplementary material. With the transcription, the scoring algorithm (Steps 3 and 4) will be implemented. Comparable effects were reported for adaptive reading dashboards (Hartmann & Quintero, 2017).

Step 3: the scoring algorithm

To score an EI response, we developed an algorithm for assessing be-passive and third-person singular -s: BePassiveDemo.java and ThirdPersonSingluarDemo. The demo algorithms employ a scale outlined in Table 2, and were used for the demonstration in this tutorial. Due to space, our demonstration is restricted to Case 4 for be-passive and Case 2 for third-person singular -s, which demand more sophisticated scoring, thereby providing a more compelling demonstration of the algorithm’s capabilities. Java scripts for all scoring scales are available in BePassiveDemo.java and ThirdPersonSingularDemo.java.

Bring in the scorer programs

To automate the scoring of be-passive and third-person singular -s, create new run configurations that point to the two programs: BePassiveDemo.java and ThirdPersonSingularDemo.java. These can be found under the EI-Scoring project → src/main/java folder → then the group.kibi.ei_scoring.scorer package. Under the package, click either the BePassiveDemo.java or the ThirdPersonSingularDemo.java program. Make sure to select each script before creating the corresponding run configuration.

Specify the scoring algorithms

The scoring algorithms are included in the getScore() function of both the BePassiveDemo.java and the ThirdPersonSingularDemo.java programs. The programs also include a sample construct for demonstration in the main() function. For example, as shown in the code block below, the sample scorer in BePassiveDemo.java has three arguments: the target sentence, which is Children should not be allowed to stay out late with their friends; the target lemma allow and the target be form be.

One sample response is provided below for testing, each one being passed into the scorer function getScore().

Set up CoreNLP

The scoring algorithm starts with an NLP preprocessing to obtain the meta-information of the response sentence and words. Here we refer to the transcription of a response as the response sentence. More specifically, we need a tokenizer that breaks down the sentence into words. A lemmatizer is also required to obtain the lemmas of the words in the sentence. For instance, because the target verb may be in different forms because of inflections, an algorithm is needed that uses the lemma of the verb to identify whether the target verbs are used in the responses. Finally, we use a Part-of-Speech (POS) tagger to obtain the POS of individual words. This is required to discern whether the verb is formed in past participles. This approach makes the scoring algorithm generalizable to different verbs, accelerating the scoring of different target words in multiple items. To derive these linguistic annotations, we utilize CoreNLP (https://stanfordnlp.github.io/CoreNLP/). The following code requests token, lemma, and POS tags using CoreNLP:

Be-passive autoscoring of case 4 The algorithm first checks if the response contains the be copular. We start by iterating through the lemmas of the response sen tences, looking for the use of be.

The iteration should be done with the sentence’s lemma list, instead of the token list, because be can be in different inflective and abbreviated forms (e.g., is, are, am, was, were, been, ’m, ’s, ’re). If we get a hit, we then check whether the next word is a verb in its past participle form, which can be identified by the POS tag of the word. We also consider cases where another word is inserted between be and the verb participle, such as is not allowed.

} In CoreNLP, the POS tagger uses the Penn Treebank tagset, which specifies that verbs in their past participle forms are tagged with “VBN”. As a result, after finding the be lemma, we would like to see if it is followed by a token tagged as VBN. Similarly, the algorithms for giving the other scores are devised by checking the tokens, the lemmas, and the POS tags of the words and their combinations. Details of the algorithms can be found in the BePassiveDemo.java file where detailed comments are also provided to help the reader understand the code.

Third-person singular-s autoscoring of case 2 We also demonstrate the algorithm for scoring the other target construct third person singular -s in the ThirdPersonSingularDemo. java file. The main() functions in the two classes show examples of applying the algorithms to some typical responses.

Validating NLP-rated scores

To customize the scripts for your own scoring, you can either (1) change the three arguments of the scorer object (target response, lemma, and target form) and type in participant responses or (2) read in the transcription and score the responses. A step-by-step demonstration of the first scoring method (i.e., manually changing the scorers by entering participant responses) can be found in

reading in transcription results from Whisper. To demonstrate the efficacy of this scoring method, we also conducted an interrater reliability (IRR) analysis between the NLP-rated scoring and those conducted by human raters from Kim and Godfroid (2023). Given the focus of this paper (the how-to tutorial), we restrict our analysis only to the sentences outlined in the coding scheme in Table 2; that is, for be-passive, ‘Children should not be allowed to stay out late with their friends’; and for third person singular -s, ‘Everyone loves to read comic books as a child’. We report three IRR measures – Fleiss’s Kappa (Fleiss, 1971), S index, and Specific Agreement [SA] (Faloticio & Quatto, 2015) – using meta-rate program in R (Norouzian, 2021). You can read in the transcription that is generated with TranscribeFolder.java in the main() function. Pass the sentences you would like to score into the function getScore(). Below is one way of reading the transcription file and scoring sentences using the same target sentence. The transcription files are included in the code repository in the folder src/main/resources/data. First, load the transcribed responses and set a file where the scores are to be stored.

Next, score the transcription and add the scores to a new column.

Interrater reliability estimates.

Target structures

Agreement (%)

Fleiss Kappa

Be-passive Third person singular -s

91.43 81.75

0.684 0.621

Fig. 5. Specific Agreement (SA) indices from meta-rate.

S index

Rows compared

S index

Lower

Upper

0.871 0.726

0.796 0.627

0.936 0.825

With the scores generated through the method above, we compared the interrater agreement between the NLP-rated and humanrated scores. An analysis was conducted on 140 responses for be-passive (Human-rated = 140; NLP-rated = 139) and 137 responses for third-person singular -s (Human-rated = 137; NLP-rated = 135).2 The result of the IRR analyses indicated acceptable to strong agreement between the two coding methods for both structures (see Table 3). In particular, the kappa coefficient suggested ’sub stantial’ agreement (k = 0.61 - 0.80) for both structures; and in the S index, stronger agreements were shown with the be-passive construct than the third person singular -s construct (i.e., ’acceptable’ S index range = 0.70 - 0.80; ’high’ range = 0.80 - 0.90; Nor ouzian, 2021). For diagnostic purposes, we visualized the SA indices to understand which categories within each structure (i.e., ’0′, ’1′, ‘NA’) contributed to the coding disagreements. As shown in Fig. 5, inconsistencies between coders appeared relatively more frequently in the ’0′coding compared to ’1′. We also note that, in both constructs, zero agreements were reached in the NA category (SA = 0), meaning all three NA cases (1 be-passive; 2 third person -s) yielded human and NLP rater disagreement. Upon inspection, we found that, of the 37 disagreement cases (12 be-passive; 25 third person -s), 32 cases arose from transcription errors, with nearly all cases involving inaccurate ASR transcription. The three NA cases were also part of the transcription errors, as the corresponding audio files were not transcribed but were scored by human raters (and thereby resulting in a zero rater agreement). Collectively, these cases suggest the importance of evaluating transcription quality prior to using NLP scoring.

Other approaches and conclusion

The tutorial shows how a rule-based approach to automatic EI response scoring can be implemented with commercial ASR services, basic NLP processing, and self-deviced rule-based scoring algorithms. This is by no means the only approach for EI response coding. For example, Isbell et al. (2023) used string edit distance, a way to measure how much two strings of texts differ, to estimate the score of EI responses and found it to be a method that could result in scores that correlate highly with human-rated scores. Neither did we mention the other more “intelligent” methods, such as machine learning methods. Since an EI response is recorded audio, it is possible to estimate the performance of the response from both signal processing and language perspectives. The former is done before the recorded response is transcribed by using acoustic features such as speech fluency, breakdowns, pitches, etc. The latter is done with the transcription by comparing how it deviates from the correct response. Bamdev et al. (2022) demonstrates how the approach works. This tutorial aims to introduce scoring EI test responses using basic NLP processing and rule-based algorithms of two linguistic structures: be-passive and third person singular -s. The coding demonstrated in this tutorial is specific to these two constructs and should not be generalized to other target forms, which may require custom scoring algorithms. We also recommend that readers inspect the quality of transcription before running the autoscoring to ensure accuracy. Despite these caveats, we hope that the tutorial serves as an initial exposure for users who may not be familiar with programming or NLP technologies, offering them a foundational understanding of how these tools can be integrated for linguistics-related automation tasks. However, mastering these technologies and applying them effectively in practical work typically requires a more comprehensive and dedicated learning process. To become proficient in utilizing computational tools for automatic analysis, we recommend a deeper exploration of key technologies, including programming languages, like Java or Python, as well as in-depth knowledge of NLP and machine learning.

Notes

More information about authentication can be found at https://platform.openai.com/docs/api-reference/authentication.We only included cases of NLP-rated scores that had corresponding human-scorings. This resulted in several NA cases in the NLPrated scores; in particular 3 cases (1 be-passive; 2 third person -s), which were due to transcription error (i.e., corresponding audio files not transcribed but were scored by human-raters).

Kathy Minhye Kim: Conceptualization, Writing – review & editing, Writing – original draft, Formal analysis. Xiaobin Chen: Writing – review & editing, Writing – original draft, Data curation. Xiaoyi Liu: Writing – review & editing, Writing – original draft.

The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

## References

Bear, E., Bodnar, S., & Chen, X (2023). Learner and linguistic factors in commercial ASR use for spoken language practice: A focus on form. In Proceedings of 9th Workshop on Speech and Language Technology in Education. Dublin, Ireland: Speech and Language Technology in Education. https://doi.org/10.21437/SLaTE.2023-31, 2023SlaTE 2023.

Hartmann, M., & Quintero, I. (2017). Adaptive dashboards for spoken fluency in classroom dialogue: Evidence from a classroom intervention. Journal of Educational Trace Data, 9(2), 211–228.

Varga, M. A. (2011). Measuring implicit and explicit linguistic knowledge: What can heritage language learners contribute? Studies in Second Language Acquisition, 33, 247–271. https://doi.org/10.1017/S0272263110000756

Davis, L., & Norris, J. (2021). Developing an innovative Elicited Imitation Task for efficient English proficiency assessment. ETS Research Report Series, 2021(1), 1–30. https://doi.org/10.1002/ets2.12338

Ellis, R. (2005). Measuring implicit and explicit knowledge of a second language: A psychometric study. Studies in second language acquisition, 27(2), 141–172. https://doi.org/10.1017/S0272263105050096

Erlam, R. (2006). Elicited imitation as a measure of L2 implicit knowledge: An empirical validation study. Applied Linguistics, 27(3), 464–491. https://doi.org/10.1093/applin/aml010

Fleiss, J.L. (1971). Measuring nominal scale agreement among many raters. Psychological bulletin, 76(5), 378.

Godfroid, A., & Kim, K. M. (2021). The contributions of implicit-statistical learning aptitude to implicit second-language knowledge. Studies in Second Language Acquisition, 43(3), 606–634. https://doi.org/10.1017/S0272263121000085

Isbell, D. R., Kim, K. M., & Chen, X. (2023). Exploring the potential of automated speech recognition for scoring the Korean Elicited Imitation Test. Research Methods in Applied Linguistics, 2(3), Article 100076. https://doi.org/10.1016/j.rmal.2023.100076

Kim, K. M., & Godfroid, A. (2023). Exploring the interface of explicit and implicit second-language knowledge: A longitudinal study. Bilingualism: Language and Cognition. https://doi.org/10.1017/S1366728922000773

Kim, K. M., Liu, X., Chen, X., & Isbell, D. (2024). A comparison of lab and web-based Elicited Imitation: Insights from explicit-implicit L2 knowledge and L2 proficiency. Studies in Second Language Acquisition, 1–22. https://doi.org/10.1017/S0272263124000214

Kim, Y., Tracy-Ventura, N., & Jung, Y. (2016). A measure of proficiency or short-term memory? Validation of an elicited imitation test for SLA research. The Modern Language Journal, 100(3), 655–673. https://doi.org/10.1111/modl.12346

Kostromitina, M., & Plonsky, L. (2022). Elicited imitation tasks as a measure of L2 proficiency: A meta-analysis. Studies in Second Language Acquisition, 44(3), 886–911. https://doi.org/10.1017/S0272263121000395

Ortega, L., Iwashita, N., Norris, J. M., & Rabie, S. (2002). An investigation of elicited imitation tasks in crosslinguistic SLA research [Paper presentation]. Second language research forum.

West, D. E. (2012). Elicited imitation as a measure of morphemic accuracy: Evidence from L2 Spanish. Language and Cognition, 4(3), 203–222. https://doi.org/10.1515/langcog-2012-0011

Yan, X., Maeda, Y., Lv, J., & Ginther, A. (2016). Elicited imitation as a measure of second linguistic proficiency: A narrative review and meta-analysis. Language Testing, 33(4), 497–528. https://doi.org/10.1177/0265532215594643

Suzuki, Y., Jeong, H., Cui, H., Okamoto, K., Kawashima, R., & Sugiura, M. (2023). fMRI reveals the dynamic interface between explicit and implicit knowledge recruited during elicited imitation task. Research Methods in Applied Linguistics, 2(2), Article 100051. https://doi.org/10.1016/j.rmal.2023.100051
