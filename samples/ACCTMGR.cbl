      *================================================================*
      * PROGRAM: ACCTMGR.cbl                                           *
      * ACCOUNT MANAGEMENT AND LOAN ORIGINATION CONTROLLER             *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. ACCTMGR.
       AUTHOR. COGNIVEX-SAMPLES.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT ACCT-MASTER-FILE ASSIGN TO 'ACCTMAST.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.
           SELECT LOAN-LEDGER-FILE ASSIGN TO 'LOANLEDG.DAT'
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  ACCT-MASTER-FILE.
       01  ACCT-MASTER-REC             PIC X(100).

       FD  LOAN-LEDGER-FILE.
       01  LOAN-LEDGER-REC.
           05  LL-ACCT-ID              PIC X(10).
           05  LL-APPROVED-AMT         PIC S9(09)V99 COMP-3.
           05  LL-RATE                 PIC 9(02)V9(04).

       WORKING-STORAGE SECTION.
       COPY CUSTCOPY.
       COPY LOANCOPY.
       01  WS-TXN-AMOUNT               PIC S9(09)V99 COMP-3 VALUE ZERO.
       01  WS-MIN-BALANCE              PIC S9(07)V99 COMP-3
                                       VALUE 500.00.
       01  WS-AUDIT-MSG.
           05  WS-AM-PROG              PIC X(08) VALUE 'ACCTMGR '.
           05  WS-AM-CODE              PIC X(06) VALUE 'AC0001'.
           05  WS-AM-ACCT              PIC X(10).
           05  WS-AM-TEXT              PIC X(60).

       PROCEDURE DIVISION.
       0000-ACCTMGR-MAIN SECTION.
       0100-PROCESS-ACCOUNT.
           OPEN I-O ACCT-MASTER-FILE.
           OPEN EXTEND LOAN-LEDGER-FILE.
           READ ACCT-MASTER-FILE INTO WS-CUSTOMER-RECORD.
           PERFORM 0200-VALIDATE-OVERDRAFT.
           PERFORM 0300-ORIGINATE-LOAN.
           CLOSE ACCT-MASTER-FILE.
           CLOSE LOAN-LEDGER-FILE.
           GOBACK.

       0200-VALIDATE-OVERDRAFT SECTION.
       0210-CHECK-BALANCE.
           IF ACCT-BALANCE < WS-MIN-BALANCE
               IF FLAG-VIP = 'Y'
                   MOVE 'VIP OVERDRAFT GRACE APPLIED' TO WS-AM-TEXT
               ELSE
                   MOVE 'F' TO ACCT-STATUS
                   MOVE 'FROZEN BELOW MINIMUM BALANCE' TO WS-AM-TEXT
               END-IF
               MOVE CUST-ID TO WS-AM-ACCT
               CALL 'AUDITLOG' USING WS-AUDIT-MSG
           END-IF.
           REWRITE ACCT-MASTER-REC FROM WS-CUSTOMER-RECORD.

       0300-ORIGINATE-LOAN SECTION.
       0310-PREPARE-REQUEST.
           MOVE CUST-ID TO LN-ACCT-ID.
           MOVE 250000.00 TO LN-PRINCIPAL.
           MOVE 36 TO LN-TERM-MONTHS.
           CALL 'RATECALC' USING WS-CUSTOMER-RECORD LN-REQUEST-DATA.
           IF LN-APPROVED
               MOVE LN-ACCT-ID TO LL-ACCT-ID
               MOVE LN-PRINCIPAL TO LL-APPROVED-AMT
               MOVE LN-EFFECTIVE-RATE TO LL-RATE
               WRITE LOAN-LEDGER-REC
           END-IF.
