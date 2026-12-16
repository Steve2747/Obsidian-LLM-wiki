---
title: "agent_skills GitHub Explained: How Plain-Text Rules Shape Socratic AI Tutoring"
source: "https://www.youtube.com/watch?v=KeopMXkMT_Y&list=PLG3nsLXx7imI&index=4"
author:
  - "[[Alex Hitt]]"
published: 2026-11-28
created: 2026-12-04
description: "agent_skills by janestreet: https://github.com/janestreet/agent_skillsThe janestreet/agent_skills repository packages a Socratic tutoring protocol as plain-text Agent Skills instructions. This overv"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=KeopMXkMT_Y)

agent\_skills by janestreet: https://github.com/janestreet/agent\_skills  
  
The janestreet/agent\_skills repository packages a Socratic tutoring protocol as plain-text Agent Skills instructions. This overview follows how socratic-tutor changes a general AI chat from immediate exposition to a structured learning flow: an intent check, diagnostic questions, a 0–5 skill map, one-question teaching turns, spaced review, and a final mixed assessment. It also explains the cognitive-science ideas named in the narration—active learning, retrieval practice, and distributed review—and the two documented usage paths: placing the skill folder in a compatible coding agent or pasting the markdown into a chatbot. The final section covers session continuity through Save State and the trade-offs of a text-based tutoring layer, including the repository’s single-skill scope and the role of worked examples for some beginners. Use the official repository above to inspect the source structure and SKILL.md.  
  
TimeStamps:  
0:00 Why immediate AI explanations can feel like learning  
0:32 Agent Skills as a plain-text tutoring protocol  
1:05 Engineering productive friction into AI instruction  
1:20 Maya’s example and the intent guard  
1:49 The 0–5 skill map and diagnostic baseline  
2:30 One-question Socratic teaching turns  
3:22 Active learning and retrieval-practice evidence  
3:55 Spaced review and the mixed assessment  
4:37 Two deployment paths and Save State  
5:02 Repository scope and pedagogical trade-offs  
5:44 How text-based tutoring fits AI learning workflows  
  
🧠 Agent Skills turns tutoring rules into portable plain text  
🗺️ Diagnostics and 0–5 skill maps track learning  
❓ One-question turns support retrieval and active recall  
🔁 Spaced review connects lessons across sessions  
  
For learners and educators, the key idea is a portable tutoring workflow rather than a separate study app: diagnostic placement, question-led practice, skill tracking, and review can live in a readable SKILL.md file. The repository’s trade-offs—manual session continuity, a single included skill, and host-model dependence—help frame where this approach fits.  
  
#AgentSkills #SocraticTutor #AITutoring

## Transcript

### Why immediate AI explanations can feel like learning

**0:00** · When you ask a standard AI chatbot to teach you something new, it wants to be helpful immediately.

**0:06** · It usually responds by dumping a massive multi-paragraphed monologue onto your screen, explaining every facet of the topic at once. Reading through those perfectly formatted summaries feels incredibly productive in the moment.

**0:18** · But cognitive psychologists call this smooth, frictionless reading the illusion of mastery.

**0:24** · It creates a temporary familiarity with the words, but it fails to build the durable neural pathways required for long-term memory.

### Agent Skills as a plain-text tutoring protocol

**0:32** · To fix this, researchers at Jane Street released an open source GitHub repository called Agent Skills.

**0:38** · Rather than requiring you to install executable software or download a massive custom-trained model, they packaged an entire tutoring protocol into a simple, portable directory of plain text instructions.

**0:51** · By loading a single file named skill.md into the agent's context window, you apply a strict behavioral filter.

**0:58** · It blocks the model's default urge to lecture and forces it to operate as a disciplined Socratic tutor.

### Engineering productive friction into AI instruction

**1:05** · We often expect technology to make learning effortless, but building actual comprehension requires deliberately engineering friction back into the AI's processing pipeline, trading the immediate gratification of an answer for the structured discipline of learning.

### Maya’s example and the intent guard

**1:20** · Imagine a learner named Maya typing teach me how hash tables handle collisions into her chat window.

**1:27** · This triggers stage one of the text-driven state machine.

**1:30** · The tutor first checks for intent through a guard rail to ensure she actually wants a full lesson rather than a quick fact. It then breaks the hash table topic down into specific sub skills and forces Maya to take a three to five question diagnostic test, explicitly withholding any hints or corrections until she finishes.

### The 0–5 skill map and diagnostic baseline

**1:49** · Once the diagnostic is complete, the AI transitions to stage two. It generates an ASCII-style skill map right in the chat, providing Maya with a strict, quantified mastery rubric each subscale.

**2:01** · This rubric explicitly tracks her progression. A score of zero means she is entirely unaware of a concept, while intermediate levels indicate she can follow along with help.

**2:11** · To reach a level five, she must prove she can teach the concept back and defend her reasoning against edge cases.

**2:17** · By strictly enforcing these first two stages, the plain text instructions compel the AI to establish an unforgiving baseline of what the user actually knows long before it offers a single piece of new information.

### One-question Socratic teaching turns

**2:30** · Now the lesson enters stage three, the core teaching loop.

**2:33** · Here, the rules restrict the AI to asking exactly one question per message.

**2:38** · It must stop typing immediately after the question mark, omitting any trailing explanations, which forces the learner to actively predict outcomes or explain the underlying mechanics.

**2:50** · If the learner's answer is vague or incorrect, the tutor follows a strict failure protocol. It refuses to provide the correct answer. Instead, it asks a narrower, targeted question designed to expose the contradiction in the learner's logic.

**3:05** · This method of forcing a student to logically defend their beliefs dates back millennia to classical Athens. It mirrors the Socratic practice of elenchus, where a teacher acts as an intellectual midwife, testing ideas against counterexamples until the student arrives at the truth on their own.

### Active learning and retrieval-practice evidence

**3:22** · This chart illustrates a massive meta-analysis of undergraduate STEM courses that validates the approach.

**3:29** · It shows that active learning protocols raise exam scores by an average of 0.47 standard deviations over passive lecturing while significantly reducing student failure rates.

**3:39** · We can also see the testing effect in action here.

**3:42** · While repeated reading yields high confidence in the first five minutes, data shows that forcing your brain to retrieve information from memory secures 61% retention at the one-week mark compared to just 40% for re-reading.

### Spaced review and the mixed assessment

**3:55** · To lock in those gains, the AI uses stage four to enforce distributed practice.

**4:01** · Without warning, the tutor will pause the current lesson and interleave questions about older concepts you studied previously, demoting your score on the skill map if you fail the review.

**4:11** · Finally, in stage five, the AI administers a comprehensive mixed assessment, combining all the subtopics into an integrative problem, but only once every specific sub skill has reached a level four or five on the map.

**4:25** · The AI's deliberate refusal to be accommodating in the short term isn't a glitch. It is exactly what engineers the productive struggle required for durable, scientifically verifiable knowledge retention.

### Two deployment paths and Save State

**4:37** · Deploying this framework doesn't require modifying an open source codebase, writing Python scripts, or managing complex dependencies. Path A drops the skill folder into a coding agent's directory, loading instructions only when triggered.

**4:50** · Path B simply paste raw markdown text into any web chatbot's prompt.

**4:55** · To maintain continuity across days, the save state command emits a text block you paste into tomorrow's chat to resume.

### Repository scope and pedagogical trade-offs

**5:02** · The project does have clear documented boundaries. The repository currently contains only this single tutoring skill, and the original developers actively decline external submissions for new skills or edits to the prompt wording. Pedagogically, researchers note that a purely Socratic approach can overwhelm absolute beginners dealing with complex interacting materials.

**5:23** · They often need to see brief worked examples before pure retrieval questions become effective.

**5:29** · Furthermore, because these instructions operate strictly as a text layer over a conversational model, they cannot guarantee factual accuracy or completely eliminate the AI's tendency to slip back into sycophancy or hallucination during long sessions.

### How text-based tutoring fits AI learning workflows

**5:44** · But despite those constraints, the achievement here is remarkable.

**5:48** · Rigorous evidence based instruction no longer relies on complex proprietary software architectures. It simply takes the right 100 lines of plain text to force an AI to stop talking, start asking, and actually teach.