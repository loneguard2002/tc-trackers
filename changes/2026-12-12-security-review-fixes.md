---
title: Security fixes from the December review
area: admin
audience: admin
help: application
---
Fixes from the security review of 1 December. Email is only sent to a mail server whose certificate is trusted. The From address in Email settings must be one address at an allowed domain, and a change to it is recorded in Activity with the old and new address. Disabling someone ends their sessions, so an old session does not work again when they are enabled. Tracker names, units and dates have sensible limits, and one tracker with unusual figures or dates no longer stops reminders or the Home page for others. Large workbooks are refused before they are read.
