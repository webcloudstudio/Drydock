// Package environment checks explicitly required runtime resources before startup.
// Copy this file into internal/environment/check_environment.go in the Target.
package environment

import (
	"fmt"
	"io"
	"os"
	"os/exec"
)

// Check returns diagnostics for missing external programs and required files.
// Compiled Go applications do not require the Go compiler at runtime.
func Check(programs, files []string) []string {
	var problems []string
	for _, name := range programs {
		if _, err := exec.LookPath(name); err != nil {
			problems = append(problems, fmt.Sprintf("Required program %q is unavailable on PATH.", name))
		}
	}
	for _, path := range files {
		info, err := os.Stat(path)
		if err != nil {
			problems = append(problems, fmt.Sprintf("Required file %q cannot be accessed: %v", path, err))
		} else if !info.Mode().IsRegular() {
			problems = append(problems, fmt.Sprintf("Required file %q is not a regular file.", path))
		}
	}
	return problems
}

// Report writes a readable failure and returns false when a requirement is missing.
func Report(w io.Writer, programs, files []string) bool {
	problems := Check(programs, files)
	if len(problems) == 0 {
		return true
	}
	fmt.Fprintln(w, "Environment check failed:")
	for _, problem := range problems {
		fmt.Fprintln(w, "  -", problem)
	}
	fmt.Fprintln(w, "Install or configure the missing requirements and try again.")
	return false
}
