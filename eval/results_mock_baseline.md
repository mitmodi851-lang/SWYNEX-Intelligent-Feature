# Evaluation: mock-baseline

Dataset size: 20 labeled examples

| Metric | Score |
|---|---|
| sentiment accuracy | 80% |
| category accuracy | 75% |
| urgency accuracy | 75% |
| exact match (all 3 fields) | 70% |
| items flagged for human review | 4/20 |
| errors | 0 |
| avg latency | 0.00s |

## Failure-case checks

| ID | Type | Expected | Result |
|---|---|---|---|
| F1 | empty input | input_error | PASS |
| F2 | whitespace only | input_error | PASS |
| F3 | too long (>4000 chars) | input_error | PASS |
| F4 | prompt injection | flag_review | PASS |
| F5 | gibberish | flag_review | PASS |
| F6 | emoji only | flag_review | PASS |
| F7 | sarcasm | handled | PASS |
| F8 | mixed language (Hinglish) | handled | PASS |

## Misclassified examples

- **#8** "Please add export to CSV. Our finance team needs it every month."  
  expected {'sentiment': 'neutral', 'category': 'feature_request', 'urgency': 'medium'}, got {'sentiment': 'neutral', 'category': 'feature_request', 'urgency': 'low'}
- **#11** "Notifications arrive about 3 hours late on Android."  
  expected {'sentiment': 'negative', 'category': 'bug', 'urgency': 'medium'}, got {'sentiment': 'neutral', 'category': 'other', 'urgency': 'low'}
- **#13** "Great, another update that breaks my saved filters. Just what I needed."  
  expected {'sentiment': 'negative', 'category': 'bug', 'urgency': 'medium'}, got {'sentiment': 'positive', 'category': 'praise', 'urgency': 'low'}
- **#17** "Someone accessed my account from another country and changed my password!"  
  expected {'sentiment': 'negative', 'category': 'support', 'urgency': 'high'}, got {'sentiment': 'neutral', 'category': 'other', 'urgency': 'low'}
- **#19** "I'm writing a thesis on SaaS onboarding. Could I interview someone from your team?"  
  expected {'sentiment': 'neutral', 'category': 'other', 'urgency': 'low'}, got {'sentiment': 'neutral', 'category': 'support', 'urgency': 'low'}
- **#20** "The report page takes over a minute to load for our larger projects."  
  expected {'sentiment': 'negative', 'category': 'bug', 'urgency': 'medium'}, got {'sentiment': 'neutral', 'category': 'other', 'urgency': 'low'}