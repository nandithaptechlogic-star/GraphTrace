      *================================================================*
      * PROGRAM: RATECALC.cbl                                          *
      * INTEREST RATE AND LOAN ELIGIBILITY ENGINE                      *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. RATECALC.
       AUTHOR. COGNIVEX-SAMPLES.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT RATE-TABLE-FILE ASSIGN TO 'RATETBL.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  RATE-TABLE-FILE.
       01  RATE-TABLE-REC.
           05  RT-TIER-KEY             PIC X(02).
           05  RT-BASE-APR             PIC 9(02)V9(04).

       WORKING-STORAGE SECTION.
       01  WS-DISCOUNT-RATE            PIC 9(01)V9(04) VALUE 0.0050.
       01  WS-MAX-AUTO-AMOUNT          PIC S9(09)V99 COMP-3
                                       VALUE 500000.00.
       01  WS-AUDIT-BLOCK.
           05  WS-AUD-PROG             PIC X(08) VALUE 'RATECALC'.
           05  WS-AUD-CODE             PIC X(06) VALUE 'RT0001'.
           05  WS-AUD-ACCT             PIC X(10).
           05  WS-AUD-MSG              PIC X(60).

       LINKAGE SECTION.
       COPY CUSTCOPY.
       COPY LOANCOPY.

       PROCEDURE DIVISION USING WS-CUSTOMER-RECORD LN-REQUEST-DATA.
       0000-RATE-MAIN SECTION.
       0100-INIT-RATES.
           OPEN INPUT RATE-TABLE-FILE.
           READ RATE-TABLE-FILE.
           CLOSE RATE-TABLE-FILE.
           PERFORM 0200-DETERMINE-TIER.
           PERFORM 0300-APPLY-ELIGIBILITY.
           PERFORM 0400-COMPUTE-PAYMENT.
           GOBACK.

       0200-DETERMINE-TIER SECTION.
       0210-SCORE-BAND.
           EVALUATE TRUE
               WHEN SCORE-PRIME
                   MOVE 'A1' TO LN-RISK-TIER
                   MOVE 06.2500 TO LN-BASE-RATE
               WHEN SCORE-NEAR-PRIME
                   MOVE 'B2' TO LN-RISK-TIER
                   MOVE 08.7500 TO LN-BASE-RATE
               WHEN OTHER
                   MOVE 'C3' TO LN-RISK-TIER
                   MOVE 12.5000 TO LN-BASE-RATE
           END-EVALUATE.
           IF SEG-PREMIUM OR SEG-CORPORATE
               SUBTRACT WS-DISCOUNT-RATE FROM LN-BASE-RATE
                   GIVING LN-EFFECTIVE-RATE
           ELSE
               MOVE LN-BASE-RATE TO LN-EFFECTIVE-RATE
           END-IF.

       0300-APPLY-ELIGIBILITY SECTION.
       0310-CHECK-LIMITS.
           IF ACCT-FROZEN OR ACCT-CLOSED
               MOVE 'N' TO LN-APPROVAL-STATUS
               MOVE LN-ACCT-ID TO WS-AUD-ACCT
               MOVE 'LOAN DECLINED DUE TO INACTIVE ACCOUNT' TO WS-AUD-MSG
               CALL 'AUDITLOG' USING WS-AUDIT-BLOCK
           ELSE
               IF LN-PRINCIPAL > WS-MAX-AUTO-AMOUNT
                   MOVE 'R' TO LN-APPROVAL-STATUS
               ELSE
                   IF SCORE-SUBPRIME AND LN-PRINCIPAL > 100000.00
                       MOVE 'N' TO LN-APPROVAL-STATUS
                   ELSE
                       MOVE 'Y' TO LN-APPROVAL-STATUS
                   END-IF
               END-IF
           END-IF.

       0400-COMPUTE-PAYMENT SECTION.
       0410-CALC-MONTHLY.
           IF LN-APPROVED
               COMPUTE LN-MONTHLY-PAYMENT =
                   (LN-PRINCIPAL * (1 + LN-EFFECTIVE-RATE)) /
                   LN-TERM-MONTHS
           ELSE
               MOVE ZERO TO LN-MONTHLY-PAYMENT
           END-IF.
