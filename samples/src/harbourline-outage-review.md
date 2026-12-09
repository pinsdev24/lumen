# Harbourline Transit: Review of the March 2026 Ticketing Outage

## 1. Summary

On Saturday 14 March 2026, the Harbourline mobile ticketing app and the ticket gates at all 38 stations stopped accepting digital tickets for 3 hours and 42 minutes, from 07:18 to 11:00. About 61,000 journeys were affected. Gate staff opened the barriers at 24 stations so that passengers could travel, and Harbourline estimates that it lost 148,000 pounds in fares that day.

The outage began when an expired security certificate stopped the fare engine, called Tidewater, from talking to the payment service run by our supplier Quaypay. Tidewater treated every failed payment check as a reason to retry, and the retries overwhelmed the shared message queue that the gates also use. The certificate was renewed at 08:51, but the queue took another two hours to recover.

This review was written by the Platform Reliability team and approved by the Chief Technology Officer, Amara Okafor. It follows our blameless review practice: it describes what our systems and processes allowed to happen, not who to blame.

## 2. Background

Harbourline runs the ferry, tram and bus network around the Calder estuary and carries about 410,000 journeys on a normal weekday. Since 2023 most passengers pay with the Harbourline app or a contactless bank card. Paper tickets are still sold at eleven staffed stations.

Three systems matter for this incident. Tidewater is the fare engine, written and run by Harbourline's Fares Platform team led by Daniel Mbeki. It works out the price of each journey and asks Quaypay to take the payment. Quaypay is an external payment processor based in Rotterdam; Harbourline has used it since 2021. The gate controllers at each station check tickets against a list that Tidewater publishes every two minutes through a shared message queue called Harbour Bus.

Harbour Bus is run by the Platform Reliability team, led by Sofia Lindqvist. It carries messages for nine systems, including Tidewater, the gate controllers, the passenger information screens and the staff rostering system.

## 3. Timeline

All times are local time on 14 March 2026.

At 07:00 the security certificate that Tidewater uses to prove its identity to Quaypay expired. Nothing failed at first, because Tidewater keeps connections open for up to eighteen minutes.

At 07:18 the first connections closed and could not be reopened. Payment checks began to fail. Tidewater retried each failed check immediately, and then again every 200 milliseconds, with no upper limit.

At 07:24 the retry traffic filled Harbour Bus. The gate controllers stopped receiving updated ticket lists, and gates began rejecting any ticket bought after 07:18.

At 07:31 the first passenger complaints arrived on social media. The station supervisor at Pike Street, Grace Adeyemi, phoned the network control centre and reported that her gates were rejecting valid tickets.

At 07:40 the on-call engineer for the Fares Platform team, Leo Hartmann, was paged. He saw thousands of failed payment checks and assumed that Quaypay was having an outage. He opened a support case with Quaypay at 07:52.

At 08:05 the network control centre told gate staff to open the barriers at busy stations. By 08:30, barriers were open at 24 stations.

At 08:20 Quaypay replied that its service was healthy and that Harbourline's certificate had expired at 07:00.

At 08:51 Leo Hartmann installed a new certificate. Payment checks started to succeed again.

At 09:10 Harbour Bus was still full. Millions of retry messages were waiting in the queue, and the gate controllers were still not receiving ticket lists. Sofia Lindqvist joined the incident and took over as incident lead.

At 09:45 the Platform Reliability team stopped Tidewater's retry messages and began to drain the queue. Passenger information screens, which also use Harbour Bus, had shown out-of-date departure times since about 07:30.

At 11:00 the queue was empty, the gates had current ticket lists and the incident was closed. Barriers were closed again by 11:20.

## 4. What went wrong

### 4.1 The certificate expired without warning

The certificate had a lifetime of one year. It was issued in March 2025 by Harbourline's internal certificate service and installed by hand. The engineer who installed it, who has since moved to another team, had set a calendar reminder, but the reminder went to a shared mailbox that nobody had read since a reorganisation in the autumn. Harbourline's monitoring checks the certificates on its public websites, but not the certificates that systems use to talk to suppliers.

### 4.2 Retries made a small failure into a large one

Tidewater's retry rule was written in 2022, when Tidewater handled a tenth of today's traffic. It retried every failed payment check without a delay that grows between attempts and without a limit on the number of attempts. When every check failed, each Saturday morning purchase produced about 300 retries a minute. At the peak, Tidewater sent 1.9 million messages a minute to Harbour Bus, roughly forty times its normal rate.

### 4.3 One queue carried unrelated traffic

Because the gate controllers, the passenger information screens and Tidewater share Harbour Bus, a fault in the fare engine stopped the gates and the screens. The gate controllers did not hold on to their last good ticket list when updates stopped; they kept only tickets bought before the last update, so every newer ticket was rejected.

### 4.4 The first diagnosis was wrong

The alerts that woke Leo Hartmann showed failed payment checks, but did not say why they failed. The error message from the connection library, "handshake failure", appears both when a supplier is down and when a certificate has expired. The team spent about forty minutes waiting for Quaypay before the real cause was found. The runbook for payment failures also told engineers to contact Quaypay first.

## 5. What went well

Station staff responded quickly. Grace Adeyemi's call at 07:31 was the first clear report that tickets were being rejected, nine minutes before our monitoring paged an engineer. The decision to open barriers kept passengers moving and avoided crowding on platforms during the morning ferry peak.

Quaypay's support team answered within 28 minutes on a Saturday and identified the expired certificate from their own connection logs. Harbourline has asked Quaypay to share those logs automatically in future.

The incident lead, Sofia Lindqvist, kept a single written log of the incident, which made this review much easier to write.

## 6. Impact

About 61,000 journeys were made while digital tickets could not be checked. Harbourline estimates lost fares of 148,000 pounds, because most passengers travelled through open barriers without paying. About 2,300 passengers who bought tickets that were then rejected have been refunded, at a cost of 9,800 pounds.

Passenger information screens showed wrong departure times for about three and a half hours. The staff rostering system was also delayed, and 40 tram drivers received their afternoon shift changes late.

Complaints to the customer service centre that day were six times the usual Saturday level. The Calder Passenger Forum, the independent group that represents passengers, has asked Harbourline to publish this review, which it has done.

## 7. Actions

Each action has an owner and a due date. Progress is reported to the Technology Committee of the Harbourline board every month.

Certificates. The Platform Reliability team will move every certificate that systems use to talk to suppliers onto automatic renewal, and will alert 30 days before any certificate expires. Owner: Sofia Lindqvist. Due: 30 April 2026.

Retries. The Fares Platform team will change Tidewater so that retries wait longer after each failure, stop after five attempts and pause entirely when more than half of recent payment checks fail. Owner: Daniel Mbeki. Due: 15 May 2026.

Separate queues. Gate traffic and passenger information will move to their own queues, so that a fault in one system cannot block the others. Owner: Sofia Lindqvist. Due: 30 June 2026.

Gates. The gate supplier, Northpoint Access Systems, will change the gate controllers so that they keep accepting tickets from their last good list for up to two hours when updates stop. Owner: Priya Raman, who manages the Northpoint contract. Due: 31 July 2026.

Diagnosis. The payment failure runbook will be rewritten so that engineers check certificates and connection errors before contacting Quaypay, and alerts will include the underlying error. Owner: Leo Hartmann. Due: 15 April 2026.

Staff reports. Calls from station supervisors about rejected tickets will page the on-call engineer directly. Owner: Grace Adeyemi, working with the network control centre. Due: 15 April 2026.

## 8. Lessons

The certificate was the trigger, but it was not the cause of a nearly four hour outage. Three design choices turned a fault that should have stopped payments for a few minutes into a network-wide failure: unlimited retries, a single queue shared by unrelated systems, and gates that forgot valid tickets when updates stopped.

The incident also showed that our people noticed the problem before our monitoring did. Harbourline will treat reports from station staff as a monitoring signal in their own right.

Finally, the shared mailbox that swallowed the renewal reminder shows how reorganisations quietly break responsibilities. The Platform Reliability team will review every shared mailbox and on-call rota after each reorganisation, starting with the one planned for September 2026.
