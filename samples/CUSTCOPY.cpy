      *================================================================*
      * COPYBOOK: CUSTCOPY.cpy                                         *
      * CUSTOMER AND ACCOUNT MASTER RECORD LAYOUT                      *
      *================================================================*
       01  WS-CUSTOMER-RECORD.
           05  CUST-ID                 PIC X(10).
           05  CUST-NAME               PIC X(40).
           05  CUST-SEGMENT            PIC X(02).
               88  SEG-RETAIL          VALUE 'RT'.
               88  SEG-PREMIUM         VALUE 'PR'.
               88  SEG-CORPORATE       VALUE 'CP'.
           05  CUST-CREDIT-SCORE       PIC 9(03).
               88  SCORE-PRIME         VALUE 720 THRU 850.
               88  SCORE-NEAR-PRIME    VALUE 640 THRU 719.
               88  SCORE-SUBPRIME      VALUE 300 THRU 639.
           05  ACCT-BALANCE            PIC S9(09)V99 COMP-3.
           05  ACCT-OVERDRAFT-LIMIT    PIC S9(07)V99 COMP-3.
           05  ACCT-STATUS             PIC X(01).
               88  ACCT-ACTIVE         VALUE 'A'.
               88  ACCT-FROZEN         VALUE 'F'.
               88  ACCT-CLOSED         VALUE 'C'.
           05  ACCT-FLAGS              PIC X(04).
           05  ACCT-FLAG-BITS REDEFINES ACCT-FLAGS.
               10  FLAG-VIP            PIC X(01).
               10  FLAG-KYC            PIC X(01).
               10  FILLER              PIC X(02).
