#include <iostream>

// Recursive function to compute the nth Fibonacci number
int fib(int n) {
    if (n <= 1) return n;
    return fib(n - 1) + fib(n - 2);
}

// Function to print the first n Fibonacci numbers using recursion
void printFibonacci(int n) {
    for (int i = 0; i < n; ++i) {
        std::cout << fib(i);
        if (i < n - 1) std::cout << " ";
    }
    std::cout << std::endl;
}

int main() {
    int n;
    std::cout << "Enter the number of Fibonacci numbers to print: ";
    std::cin >> n;
    if (n < 0) {
        std::cerr << "Please enter a non-negative integer." << std::endl;
        return 1;
    }
    printFibonacci(n);
    return 0;
}
