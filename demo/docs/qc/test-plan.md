# Test plan: Sign-in 1.0

## Scope
The sign-in page, the password check and the lock-out rule of the demo application, version 1.0.

## Out of scope
Single sign-on, password reset and the sign-up page. They are covered by separate plans.

## Approach
Automated tests cover a valid sign-in, a wrong password and the lock-out. The wording of the error message is checked by a person. QC runs everything in the test environment.

## Entry criteria
Build 1.0 is available in the test environment, the test account exists and the acceptance criteria are agreed.

## Exit criteria
All P1 cases pass, at least 95% of all cases pass, no open critical or high defects, and every acceptance criterion is verified.

## Test data and environments
Test environment TEST-1 with the synthetic account qa-user-1. No real personal data is used.

## Risks
- R-1: Valid users cannot sign in | level: high | mitigation: TC-1
- R-2: An account is not locked after repeated failures | level: medium | mitigation: TC-4
- R-3: The error message reveals which part was wrong | level: medium | mitigation: TC-2, TC-3

## Test cases

### TC-1: Sign in with valid credentials
Covers: AC-1
Type: automated
Priority: P1
Risk: R-1
Preconditions: Account qa-user-1 exists and is active
Steps:
1. Open the sign-in page
2. Enter the email and password of qa-user-1 and submit
Expected: The dashboard opens within 3 seconds

### TC-2: Wrong password is refused
Covers: AC-2
Type: automated
Priority: P2
Risk: R-3
Steps:
1. Open the sign-in page
2. Enter the email of qa-user-1 and a wrong password and submit
Expected: The sign-in is refused and an error message is shown within 3 seconds

### TC-3: Error message wording
Covers: AC-2
Type: manual
Priority: P2
Risk: R-3
Steps:
1. Trigger the error as in TC-2
2. Read the message shown
Expected: The message says the email or password is wrong and does not say which one

### TC-4: Account is locked after 3 failures
Covers: AC-3
Type: automated
Priority: P1
Risk: R-2
Steps:
1. Submit a wrong password 3 times in a row for qa-user-1
2. Submit the correct password
Expected: The sign-in is refused with a lock message for 15 minutes
