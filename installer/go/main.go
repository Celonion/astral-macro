package main

import (
	"embed"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

const version = "1.3.0-beta.1"

//go:embed payload.zip installer.ps1 assets/*
var files embed.FS

func msgBox(text string) {
	user32 := syscall.NewLazyDLL("user32.dll")
	proc := user32.NewProc("MessageBoxW")
	t, _ := syscall.UTF16PtrFromString(text)
	c, _ := syscall.UTF16PtrFromString("Astral Macro")
	proc.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x10)
}

func write(path, name string) error {
	data, err := files.ReadFile(name)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return os.WriteFile(path, data, 0o644)
}

func main() {
	tmp, err := os.MkdirTemp("", "AstralSetup-")
	if err != nil {
		msgBox("Не удалось создать временную папку: " + err.Error())
		os.Exit(1)
	}
	defer os.RemoveAll(tmp)

	script := filepath.Join(tmp, "installer.ps1")
	payload := filepath.Join(tmp, "payload.zip")
	assets := filepath.Join(tmp, "assets")
	for _, f := range [][2]string{{script, "installer.ps1"}, {payload, "payload.zip"},
		{filepath.Join(assets, "logo_256.png"), "assets/logo_256.png"},
		{filepath.Join(assets, "logo_64.png"), "assets/logo_64.png"}} {
		if err := write(f[0], f[1]); err != nil {
			msgBox("Не удалось распаковать установщик: " + err.Error())
			os.Exit(1)
		}
	}

	root := os.Getenv("SystemRoot")
	if root == "" {
		root = `C:\Windows`
	}
	ps := filepath.Join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	cmd := exec.Command(ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-WindowStyle", "Hidden",
		"-File", script, "-Payload", payload, "-Assets", assets, "-Version", version)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if err := cmd.Run(); err != nil {
		if _, ok := err.(*exec.ExitError); !ok {
			msgBox("Не удалось запустить установщик (нужен Windows PowerShell): " + err.Error())
			os.Exit(1)
		}
	}
}
