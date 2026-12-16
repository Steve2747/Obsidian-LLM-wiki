---
title: "The Mathematics of Optimal Bet Sizing"
source: "https://www.youtube.com/watch?v=4FdseIp6jiI&list=PLG3nsLXx7imI&index=3"
author:
  - "[[The Synthetic Mind]]"
published: 2026-11-02
created: 2026-12-03
description: "In this video, we derive the Kelly Criterion to understand how to size bets mathematically for optimal long-term wealth growth. We examine why maximizing expected return often leads to bankruptcy and"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=4FdseIp6jiI)

In this video, we derive the Kelly Criterion to understand how to size bets mathematically for optimal long-term wealth growth. We examine why maximizing expected return often leads to bankruptcy and how geometric growth resolves this paradox. We also analyze the trade-offs of the formula and why fractional Kelly betting is widely favored in practice. #KellyCriterion #QuantitativeFinance #ProbabilityTheory #AppliedMathematics

## Transcript

**0:00** · In 2016, researchers gave 61 people $25 and a coin they were told lands heads 60%of the time. For 30 minutes, they could bet whatever they liked on each flip at even money and keep up to $250.

**0:14** · Every one of them had the edge on every flip and still 28%walked away with nothing. What differed was how much each person bet. The obvious way to decide is to look at the average. Bet $1 on heads and 60%of the time you win a dollar while 40%of the time you lose one. So, on average, every dollar you bet earns 20 cents. So, a bigger bet looks better and the biggest bet is everything you have.

**0:39** · But going all in means a single tails takes you to zero and the chance of surviving 10 flips that way is about six in a thousand. A tiny bet is safe but barely grows your money. So, somewhere between too timid and all in, there has to be an amount that's exactly right. That amount is called the Kelly criterion and it says to bet a fixed fraction of whatever you have right now.

**1:03** · For an even money bet, the fraction is your chance of winning minus your chance of losing, which here is 60 minus 40 or 20%. With $25, your first bet is five.

**1:13** · Win and you've got 30 and your next bet is six. Lose and you've got 20 and your next bet is four. So, you never hit zero. So, why 20%rather than 40? Your money multiplies from flip to flip rather than adding up. Betting 20%a win multiplies your bankroll by 1.2 and a loss multiplies it by 0.8. Over 100 flips, you'll see about 60 heads and 40 tails and since the order doesn't matter, your typical result is 1.2 multiplied by itself 60 times times 0.8 multiplied by itself 40 times.

**1:46** · That comes to about seven and a half times your money. So, $25 becomes about 187.

**1:54** · Now try 40%where a win is 1.4 and a loss is 0.6. After the same 100 flips, that leaves you with about $19, less than you started with. A loss hurts more than an equal win helps since after losing 40% you need a 67%gain to get back to even.

**2:13** · Plot that typical growth against the fraction you bet and it climbs, peaks at exactly 20%and falls back through zero just short of 40. In a simulation of the experiment, 100,000 players bet 20%on 300 flips. About 94 in 100 reached the $250 cap compared with 21 in 100 of the real players. Kelly's one weak spot is that it assumes you know your edge exactly.

**2:38** · If the coin landed heads only 55%of the time, the right bet would be 10%and your 20%would be twice Kelly where your money stops growing. That's why most professionals bet half Kelly, giving up about a quarter of the growth for much smaller swings. For more content like this, please check out our YouTube channel and subscribe.