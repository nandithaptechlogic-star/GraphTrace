      *================================================================*
      * COPYBOOK: LOANCOPY.cpy                                         *
      * LOAN PARAMETERS AND INTEREST RATE STRUCTURE                    *
      *================================================================*
       01  LN-REQUEST-DATA.
           05  LN-ACCT-ID              PIC X(10).
           05  LN-PRINCIPAL            PIC S9(09)V99 COMP-3.
           05  LN-TERM-MONTHS          PIC 9(03).
           05  LN-RISK-TIER            PIC X(02).
               88  TIER-LOW            VALUE 'A1'.
               88  TIER-MEDIUM         VALUE 'B2'.
               88  TIER-HIGH           VALUE 'C3'.
           05  LN-BASE-RATE            PIC 9(02)V9(04).
           05  LN-EFFECTIVE-RATE       PIC 9(02)V9(04).
           05  LN-MONTHLY-PAYMENT      PIC S9(07)V99 COMP-3.
           05  LN-APPROVAL-STATUS      PIC X(01).
               88  LN-APPROVED         VALUE 'Y'.
               88  LN-DECLINED         VALUE 'N'.
               88  LN-MANUAL-REVIEW    VALUE 'R'.
