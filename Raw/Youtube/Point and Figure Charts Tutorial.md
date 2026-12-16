---
title: "Point and Figure Charts: Tutorial"
source: "https://www.youtube.com/watch?v=XuhQhQid1bc&list=PLG3nsLXx7imI&index=5"
author:
  - "[[TradingView]]"
published: 2024-07-10
created: 2026-12-03
description: "Today's video covers Point and Figure charts on TradingView. Point and figure charts that focus entirely on price movements. Unlike traditional candlestick or line charts, which plot price against tim"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=XuhQhQid1bc)

Today's video covers Point and Figure charts on TradingView. Point and figure charts that focus entirely on price movements. Unlike traditional candlestick or line charts, which plot price against time, point and figure charts only record price changes that meet a predefined criteria, typically a minimum amount of price movement.  
  
Each column on a point and figure chart consists of either X's or O's, representing uptrends and downtrends respectively. These charts do not consider time, which makes them particularly useful for identifying clear trends and key support and resistance levels.  
  
A new X is added to the chart when prices rise by a specified amount (box size), and an O is added when prices fall by the same amount.  
  
This video covers the basics of Point and Figure charts and also dives into advanced concepts.  
  
#tradingview  
  
Try TradingView: https://www.tradingview.com  
Get $15 on TradingView for you and your friend: https://www.tradingview.com/share-your-love/  
Follow us on Twitter: https://twitter.com/tradingview/  
Follow us on Facebook: https://www.facebook.com/tradingview

## Transcript

### Point and figure basics

**0:01** · Traders today's tutorial is going to cover point and figure charts on trading view so if you're looking to learn what these X's and O's on the chart mean this video is for you because we are walking through the point and figure chart type which you can see we have selected right here we select point and figure from our chart type menu and now we see the point and figure chart and by the way for those of you who are curious this chart

**0:28** · is fundamentally different than for example a line chart or even a Candlestick chart because it is not based on time at all and we're just going to give you a quick example so here is a daily chart of gold gc1

**0:45** · exclamation mark is gold Futures so we're charting gold Futures and as you can see we can currently look back to about 2023 on this current chart type we're recording this video in 2024 so each candle shows a day of trading so we know each candle shows a full day because we're on a daily chart but if you go to for example a point and figure chart the view just totally changes and if we zoom in as well we can see that the time scale down

**1:14** · here is formatted a little bit differently and we're quite zoomed in but we can see all the way back to 2014 and you can even see the space from 2016 to 2018 is quite compressed compared to other dates and that's because a point figure chart is not based on time at all time is totally irrelevant to these chart types and if you're looking to learn more about these chart types well I've recorded videos about all of these charts at the bottom here and these are known for just

**1:44** · plotting price based on the movement of the asset that means you're only going to see an X or or Circle depending on how the asset moves so these chart types are all about price action they remove time from the equation let me give you one more example let's say for example gold stayed at this price for the next 3

**2:08** · months well you would come back to this chart and just see this same exact X so now you know the basics of Point figure charts and that's the simple fact that these X's and O's are drawn based off of how price action moves so if gold were to suddenly shoot down $30 $40 well

**2:26** · you're probably going to see a circle drawn right right on the new column to the right of these X's here and now let me now explain a rather important concept about Point figure charts before we move into the details about creating the parameters for these X's and O's and let me start by saying that imagine there are boxes on this chart and these

### Understanding X's and O's

**2:50** · boxes surround the X's or surround the O's and you decide how large you want those boxes to be do you want them to be $1 $30 $ do you want them to be percentage based say 5% which would mean there's a box draw every 5% move and

**3:07** · when do you want X's to be drawn in those boxes and when do you want O's to be drawn in those boxes now that is the starting point of the point and figure chart so you are essentially defining the way you want this chart to Mark new X's or new O's depending on the price action and when you double click on the chart you're going to see Source box siiz assignment method ATR length reversal amount and this is how you get to control what size boxes you want for

**3:37** · these X's and O's to be drawn into now the next step is to understand well why are we drawing x's and o's in these boxes x's mean the price is going up so you can see it's green the X's are stacked on top of each other you know price went up so we check a box in the X it's almost like Tic teac toe but that's a you know there's no other relation to tic teac toe just that there's x's and O but the same way you draw an X in a Tic Tac Toe box that's what's happening here so we have defined the size of the Box using these specific details right here

**4:12** · and then we are drawing X's within those boxes or O's within those boxes now as we mentioned X's are going up and they're green O's mean it's going down and they're red now a few key rules about point and figure charts that we're now going to walk you through as you get the foundation for understanding this them is that you can never have x's and o's in a column so if you see a column in a point and figure chart it's always going to be X's O's X's O's X's O's

**4:42** · because you can also never have for example red O's followed by Red O's followed by Red O's it's always going to be one or the other switching as you go forward and keep in mind these charts are always read from left to right so

**4:57** · we're not reading this chart backward I'm only showing you the prior O's here or Circles of course just to make sure that you see that it goes green X's red circles green X's red circles green X's red circles so now you know that that is the next fundamental thing about Point figure charts so now why are the X's

### Chart settings and parameters

**5:18** · drawn here and when do the O's get drawn the O's get drawn when price Moves In A reversal fashion so remember these X's here are showing price going up that means these O's are showing price going down so if suddenly a o was drawn here

**5:34** · and an O was drawn here now in the next sequence of columns well now you know price has reversed it was previously going up and that's because it was moving according to the box size that you defined it was moving up through those boxes but then suddenly It reversed and now we're drawing O's so hopefully that makes sense and if not we're going to walk you through now the Box settings to really illustrate what's

**5:59** · important an about the point figure chart types and how to use them before we go into the chart settings here chart settings symbol as we mentioned Source box size ATR length reversal amount let us just show you how you know you're on a point and figure chart as you can see it says gold Futures one day we're on a daily interval says comx that's our data provider and then you see PNF PNF is

**6:23** · another way to say point and figure so if you ever see PNF you know point and figure you're well on your way to already being a a great trading view chartist in that you now know the basics of Point figure you know what it's called you know its acronyms you can spot it from a mile away you know the foundations of the X's and O's and you know it's not time based it's only based on price action each X is drawn only if move only if price moves upward in a certain way these circles are only drawn

**6:50** · when price moves downward in a circle way and you only get a new column when there is a reversal that you define and you can see actually once you get good that you read those specific parameters right here ATR is average true range well if we open up the chart settings check it out box size assignment method is ATR we also have traditional and we

**7:12** · have percentage ltp and you'll observe that the chart changed on each of those so actually we're going to double click here and once again by the way now it says percentage ltp then it tells us the parameters of those boxes 1% 253 and by the way let us just show this really quick it says percentage ltp

**7:34** · and here's our Point figure chart let's go to ATR changes let's go to traditional changes that's because the boxes are being created based off of different calculation methods so how about we walk through now the chart settings so you know exactly what they're for well if we doubleclick on

### Configuring box size methods

**7:52** · the chart get the chart settings open we see our sources are closed there's also HL high low but let's use source so that's to close and that's going to pull from the time interval that we have selected here one day so the closing price on this daily chart then it says box size assignment method ATR that means average true range

**8:12** · but we could also have traditional or percentage ltp average true range is just what it sounds like it's the average true range of the symbol you're looking at and then you can add the length so do you want the average true range over the last 14 days do you want the average true range over the last five days do you want the average true range over the last 30 the choice is ultimately yours and it's 30 days because we're looking at a daily chart so you can customize this and change it depending on the interval you're looking at let's just go back to 10 so our

**8:43** · average true L true L true range length is 10 now reversal amount is three so that means we need to have a the condition satisfied perfectly in order for a red circle to be drawn it has to break out of that average true range in the opposite direction to then get a red

**9:05** · circle and if we open up our chart settings for example and now walk through traditional which by the way traditional is going to be points or dollars so if we're looking at for example a chart of apple and we have traditional selected well that's rather simple isn't it it's traditional it's it's a it's a dollar so let's double click and let's change this around we're on a daily chart our box size says 10 our reversal says three let's not do $10 how about we do one so let's just do $1

**9:38** · and you can just see how quickly the chart by the way expanded and now there's more data that's because now our boxes where the X's and O's are drawn are a dollar each not $10 each why we go to five and watch it change again so what's happening here is we are getting X's being drawn upward every $5 move that occurs so if if goes up again now to 230 plus we're going to get a whole new X being drawn up here and you

**10:06** · can actually see that quite literally by checking the data you can see this apple right now is at what looks to be about it's in this $225 range and you can see price is perfectly matched up to 225 if you go down you're going to see 220 if you go down you're going to see $25 so each X is moving down $5 each you can literally test out your box size by running running your numbers over each X now the

**10:32** · reversal amount is three so you're going to need a reversal amount that's going to have to occur based off of whether or not it moves down this box size five times or $5 time 3 so you're basically

**10:48** · saying only draw a red circle If It Moves down $15 that marks a reversal watch these red circles change if we go to two you can see now it's changed pretty dramatically because now we've made the reversal a lot easier it's not as sort of difficult to reverse it went from 5 \* 3 to 5 \* 2 so our reverse amounts two watch what happens if we do change it to five well there's not that many reversals now because guess what we changed it to quite literally fullon $25

**11:21** · moves to mark an entirely new reversal so hopefully by now you're starting to understand that you are the creat of your point and figure chart and how important it is that you get to create the X's and O's that you want drawn in front of you based off of your trading style so for example if you are looking for breakouts only based off of dollar moves you should create a pointand figure chart and just watch that chart don't let time persuade you or trick you

### Customizing and using PNF

**11:50** · into doing anything just set up your chart to only track price action remove time from the equation and F follow accordingly so if we double click Again by the way we can even make our boxes percentage based and you guessed it this means each this means each box is drawn based off of a percentage move right now it's 1% so you can imagine each each box being a 1% move if we double click and change this to 10% well that's a that's a fairly large box in fact it's such a large box that the chart does not even

**12:23** · fully render all through time as you might think cuz it's just simply too large of a box Bo and we're going to want to shrink that let's go back to 5% you can see that even shows us a little too much data even as well what if we go to 2% and this is quite this is a quite a

**12:42** · good look so you're going to want to make sure that you test and iterate on the box sizes that you wish to create so now we've set it to 2% that means each box is 2% and our reversal still three but if you want to make the reversals happen more often let's want to do one so B every 2% move let's just reverse it

**13:02** · that's a pretty cool chart actually if you are someone looking to trade spe specific percentages on a point and figure chart and hopefully that especially opens up your eyes in terms of what's possible on the box assignment method so if you're trading percentage moves you can quite literally type that in and just wait for those percentage moves before you ever trade and that is why Traders use point and figure charts

**13:27** · so ideally by the time you're done watching this and made it this far you know how Point figure charts work and it's also important at this time just to remind you that you can customize your point figure chart as you would any other chart you can change the color of the up bars which are green Green's going up the down bars are red please select a color of your choice

**13:47** · let's keep it red you can have projection bars as well which are sort of showing you that the next X is going upward or downward or Circle downward and you can build this chart to your specific needs as needed and we hope that you enjoyed this video and in future videos I'm going to make some really specific introductions into how you can draw on point and figure charts create trend lines maybe think about a long-term investment or trade idea and

**14:13** · some other ways to utilize these specific charts that are not time based but are specifically price action based so I hope this video helped you helped you get started with this point figure chart please leave any questions or comments below and be sure to subscribe to our YouTube channel to get these updates all the time and check out our help center thanks so much for watching