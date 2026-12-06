*** Settings ***
Library    shop.py

*** Test Cases ***
Discount Valid
    ${p}=    Price With Discount    ${100}    ${20}
    Should Be Equal As Numbers    ${p}    80

Discount Invalid
    Run Keyword And Expect Error    *    Price With Discount    ${100}    ${60}

Shipping Boundary 50
    ${s}=    Shipping    ${50}
    Should Be Equal As Numbers    ${s}    0

Checkout Needs Login
    ${c}=    Can Checkout    ${2}    ${False}
    Should Not Be True    ${c}

Stock After Order
    ${s}=    Stock After    ${10}    ${3}
    Should Be Equal As Numbers    ${s}    7

Stock Not Enough
    Run Keyword And Expect Error    *    Stock After    ${1}    ${2}
