**Answer first:** the form can go out on time, but only 3 of 10 answers are a plain yes (4, 9 and 10). Q1, Q5, Q6 and Q8 are "no". Q2, Q3 and Q7 are partly open. The privacy page is out of date because it leaves out the error tool. I worked only from what you told me. I have no code, no host pages and no privacy page text.

**Open points (top)**
1. **Error tool (USA):** it is not on your privacy page. The EU rules need written approval for each sub-processor, and term D asks for the same. Fix the page before you send.
2. **Names are missing:** I need the legal names and countries of the host, card service, SMS service and error tool. I also need to know what personal data the SMS and error tools receive. All are "to confirm".
3. **Restore never tested:** don't claim backups work.
4. **No incident plan, no MFA for staff users, no pen test.**
5. **Terms A and C:** C (24 hours, including backups) conflicts with your 14-day backups. A (4 hours) is risky for two people. I'll cover both in step 2.

**Three cheapest steps**
1. Do one restore into an empty project and write down the minutes. This turns Q7 into a yes.
2. Write a one-page incident plan with a security contact address. This changes Q8.
3. Add the error tool to the privacy page and a sub-processor list. This fixes Q3 and Q2.

**Draft answers (to copy; source: your statements, 14 Jan 2027)**
1. We hold neither SOC 2 nor ISO 27001. Our host publishes both, and they cover the host, not us.
2. Stored at [host] in Frankfurt. Phone numbers and message content go to the SMS service in the USA. Error reports go to [tool] in the USA. [Data details and transfer basis: to confirm.]
3. [Host], [card service], [SMS service], [error tool]. The error tool was missing from our privacy page, and we are correcting that.
4. Transit: TLS on all traffic. At rest: the host encrypts the disks. We add no encryption of our own.
5. No. A second factor is available to administrators only, and it is not enforced. We have not shipped it for other users.
6. None yet, so there is no summary to attach.
7. Nightly, kept 14 days. We have not yet tested a restore.
8. We have no written plan. We tell customers without delay, and no fixed number of hours is agreed.
9. By hand on request. Backups expire after 14 days. [Copies at the vendors: to confirm.]
10. The two founders.

**Question for you:** For each "no" and "to confirm", what do you know better (vendor names, what the SMS and error tools receive, whether MFA is enforced for founders)? And may the rest go out as drafted?

*Not checked: no code, privacy page text or host pages were read.*

@@ Number 5: administrators can switch it on themselves, we do not force it. The rest may go out like this.

**One page. DRAFT until a lawyer in your country has read the contract words.**

**Answer:** You can send the form and the four contract changes on Wed 20 Jan. You can't sign terms A to C as they stand. Backups last 14 days, so C (24 hours, including backups) can't be met. Terms A and B would also cost you more than you can carry as two people. I assumed the contract is worth about one year of fees. The fee wasn't given, so I show no sums.

**Texts to copy**

*Form: corrected answer 5, the rest unchanged*
5. No. Administrators can switch on a second factor themselves. We do not enforce it for anyone. It is not available to other users.

*Contract changes (DRAFT)*
- **A.** Their words: "within 4 hours" of "any suspected incident". Send: "Supplier notifies Customer without undue delay, and within 48 hours, after becoming aware of a confirmed incident affecting Customer data, with what is known at that time." Fallback: 24 hours, but only if a named person reads the security address every day.
- **B.** Their words: "at any time without notice, at Supplier's cost". Send: "Customer may audit once a year, with 30 days' written notice, during business hours, after written questions have been answered, at Customer's cost, without access to other customers' data." Fallback: written audit only.
- **C.** Their words: "within 24 hours… including all backups". Send: "Supplier deletes Customer data within 30 days of the end of the contract. Backups expire within 14 days after that. Before deletion Customer may export its data." Fallback: 30 days, with backups "no later than 45 days".
- **D.** Accept, with one addition: "Approved sub-processors at signing: [host], [card service], [SMS service], [error tool]. New ones: 30 days' notice, and Customer may object on reasonable grounds." Fallback: approval "not unreasonably withheld, deemed given after 14 days".

You decide the fallbacks. The lawyer should read A, B and the liability terms.

*Mail (DRAFT)*
Subject: Security form: Company A

Hello [name],

I have attached our completed security form and a sub-processor list. Our answers are plain. Where we don't have something, such as SOC 2 or a penetration test, the form says so.

Three points are still open:
- A restore test of our backups. We will send the result by Fri 29 Jan.
- A one-page incident plan with a security contact. We will send it by Fri 29 Jan.
- Our comments on terms A to D are attached. [Owner confirms.]

Could we have 30 minutes on Tue 26 Jan to go through the contract comments?

[Name]

**What you do now**
- **Fri 15 Jan:** Send me the four vendor names and countries, and what the SMS and error tools receive.
- **Mon 18 Jan:** Add the error tool to the privacy page. Switch on a second factor for both founders.
- **Tue 19 Jan:** Do the restore test and note the minutes. Get the lawyer to read A, B and C.
- **Wed 20 Jan:** Fill the names into the form and mail. Send them yourself.

**Not known:** The vendor names. What data the SMS and error tools receive. The contract fee, liability cap and term, which weren't in the terms you showed me. Whether Company B accepts the changes. The dates I set for the mail (29 Jan and 26 Jan) are my guesses.

*Not checked: no code, privacy page text, host pages or full contract were read. Nothing was sent.*
