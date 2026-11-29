param(
    [Parameter(Mandatory = $true)][string]$Payload,
    [Parameter(Mandatory = $true)][string]$Assets,
    [string]$Version = '1.0.0'
)
# Astral Macro - установщик (WPF). Запускается из AstralMacro-Setup.exe
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ErrorActionPreference = 'Stop'
$script:LogFile = Join-Path $env:TEMP 'AstralMacro-Setup.log'
$script:DefaultDir = Join-Path $env:LOCALAPPDATA 'Programs\Astral Macro'

$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Установка Astral Macro" Width="800" Height="540"
        WindowStyle="None" AllowsTransparency="True" Background="Transparent"
        ResizeMode="NoResize" WindowStartupLocation="CenterScreen" FontFamily="Segoe UI"
        SnapsToDevicePixels="True" UseLayoutRounding="True">
  <Window.Resources>
    <Style x:Key="Pill" TargetType="Button">
      <Setter Property="Foreground" Value="White"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="22" Padding="30,12">
              <Border.Background>
                <LinearGradientBrush StartPoint="0,0" EndPoint="1,1">
                  <GradientStop Color="#8B5CF6" Offset="0"/>
                  <GradientStop Color="#22A9E8" Offset="1"/>
                </LinearGradientBrush>
              </Border.Background>
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="Opacity" Value="0.86"/></Trigger>
              <Trigger Property="IsPressed" Value="True"><Setter TargetName="bd" Property="Opacity" Value="0.7"/></Trigger>
              <Trigger Property="IsEnabled" Value="False"><Setter TargetName="bd" Property="Opacity" Value="0.35"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Ghost" TargetType="Button">
      <Setter Property="Foreground" Value="#EEEBFF"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" CornerRadius="12" Padding="16,9" Background="#1C1C3B" BorderBrush="#2A2A52" BorderThickness="1">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="Background" Value="#2A2A52"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="WinBtn" TargetType="Button">
      <Setter Property="Foreground" Value="#9C9AC9"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Width="34" Height="30" CornerRadius="8" Background="Transparent">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="bd" Property="Background" Value="#2A2A52"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="CheckBox">
      <Setter Property="Foreground" Value="#EEEBFF"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Margin" Value="0,0,0,10"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="CheckBox">
            <StackPanel Orientation="Horizontal" Background="Transparent">
              <Border x:Name="box" Width="20" Height="20" CornerRadius="6" Background="#1C1C3B"
                      BorderBrush="#3A3A70" BorderThickness="1" VerticalAlignment="Center">
                <Path x:Name="tick" Data="M4,10 L8,14 L16,5" Stroke="White" StrokeThickness="2"
                      StrokeStartLineCap="Round" StrokeEndLineCap="Round" StrokeLineJoin="Round"
                      Visibility="Collapsed"/>
              </Border>
              <ContentPresenter Margin="10,0,0,0" VerticalAlignment="Center"/>
            </StackPanel>
            <ControlTemplate.Triggers>
              <Trigger Property="IsChecked" Value="True">
                <Setter TargetName="box" Property="Background" Value="#8B5CF6"/>
                <Setter TargetName="box" Property="BorderBrush" Value="#8B5CF6"/>
                <Setter TargetName="tick" Property="Visibility" Value="Visible"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="ProgressBar">
      <Setter Property="Height" Value="10"/>
      <Setter Property="Minimum" Value="0"/>
      <Setter Property="Maximum" Value="100"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="ProgressBar">
            <Grid>
              <Border Background="#1C1C3B" CornerRadius="5"/>
              <Border x:Name="PART_Track">
                <Border x:Name="PART_Indicator" HorizontalAlignment="Left" CornerRadius="5">
                  <Border.Background>
                    <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                      <GradientStop Color="#8B5CF6" Offset="0"/>
                      <GradientStop Color="#22D3EE" Offset="1"/>
                    </LinearGradientBrush>
                  </Border.Background>
                </Border>
              </Border>
            </Grid>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style TargetType="TextBox">
      <Setter Property="Background" Value="#1C1C3B"/>
      <Setter Property="Foreground" Value="#EEEBFF"/>
      <Setter Property="CaretBrush" Value="White"/>
      <Setter Property="BorderBrush" Value="#2A2A52"/>
      <Setter Property="Padding" Value="10,9"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="SelectionBrush" Value="#6D3FE0"/>
    </Style>
  </Window.Resources>

  <Grid Margin="16">
    <Border x:Name="Root" CornerRadius="20" Background="#0C0C1E" BorderThickness="1">
      <Border.BorderBrush>
        <LinearGradientBrush StartPoint="0,0" EndPoint="1,1">
          <GradientStop Color="#8B5CF6" Offset="0"/>
          <GradientStop Color="#2A2A52" Offset="0.5"/>
          <GradientStop Color="#22D3EE" Offset="1"/>
        </LinearGradientBrush>
      </Border.BorderBrush>
      <Border.Effect><DropShadowEffect BlurRadius="28" ShadowDepth="0" Opacity="0.65" Color="#000000"/></Border.Effect>
      <Grid>
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="280"/>
          <ColumnDefinition Width="*"/>
        </Grid.ColumnDefinitions>

        <!-- левая панель -->
        <Border x:Name="LeftPanel" Grid.Column="0" CornerRadius="19,0,0,19">
          <Border.Background>
            <LinearGradientBrush StartPoint="0,0" EndPoint="0.8,1">
              <GradientStop Color="#2A1470" Offset="0"/>
              <GradientStop Color="#150B3A" Offset="0.55"/>
              <GradientStop Color="#08323F" Offset="1"/>
            </LinearGradientBrush>
          </Border.Background>
          <Grid>
            <Canvas IsHitTestVisible="False">
              <Ellipse Width="2" Height="2" Fill="White" Opacity="0.9" Canvas.Left="40" Canvas.Top="36"/>
              <Ellipse Width="3" Height="3" Fill="#A78BFA" Opacity="0.9" Canvas.Left="212" Canvas.Top="70"/>
              <Ellipse Width="2" Height="2" Fill="White" Opacity="0.6" Canvas.Left="120" Canvas.Top="24"/>
              <Ellipse Width="2" Height="2" Fill="#22D3EE" Opacity="0.8" Canvas.Left="236" Canvas.Top="190"/>
              <Ellipse Width="2" Height="2" Fill="White" Opacity="0.7" Canvas.Left="30" Canvas.Top="250"/>
              <Ellipse Width="3" Height="3" Fill="White" Opacity="0.5" Canvas.Left="190" Canvas.Top="320"/>
              <Ellipse Width="2" Height="2" Fill="#F472B6" Opacity="0.8" Canvas.Left="64" Canvas.Top="400"/>
              <Ellipse Width="2" Height="2" Fill="White" Opacity="0.6" Canvas.Left="228" Canvas.Top="452"/>
              <Ellipse Width="2" Height="2" Fill="White" Opacity="0.8" Canvas.Left="150" Canvas.Top="480"/>
            </Canvas>
            <StackPanel Margin="32,56,24,24" VerticalAlignment="Top">
              <Image x:Name="Logo" Width="88" Height="88" HorizontalAlignment="Left" RenderOptions.BitmapScalingMode="HighQuality"/>
              <StackPanel Orientation="Horizontal" Margin="0,22,0,0">
                <TextBlock Text="ASTRAL" Foreground="White" FontSize="26" FontWeight="Bold"/>
                <TextBlock Text=" MACRO" Foreground="#22D3EE" FontSize="26" FontWeight="Bold"/>
              </StackPanel>
              <TextBlock Text="бесплатный · удобный · красивый" Foreground="#A9A6DA" FontSize="12" Margin="0,4,0,0"/>
              <StackPanel Margin="0,34,0,0">
                <TextBlock Text="✦  Режим Lite: Summer и Mist" Foreground="#D9D6FF" FontSize="12.5" Margin="0,0,0,10"/>
                <TextBlock Text="✦  Режим Dev: все функции" Foreground="#D9D6FF" FontSize="12.5" Margin="0,0,0,10"/>
                <TextBlock Text="✦  Ярлык и удаление в один клик" Foreground="#D9D6FF" FontSize="12.5"/>
              </StackPanel>
            </StackPanel>
            <TextBlock x:Name="VerText" Text="v1.0.0" Foreground="#7D7AB5" FontSize="11"
                       VerticalAlignment="Bottom" HorizontalAlignment="Left" Margin="32,0,0,24"/>
          </Grid>
        </Border>

        <!-- правая часть -->
        <Grid Grid.Column="1">
          <Grid x:Name="Drag" Height="46" VerticalAlignment="Top" Background="Transparent">
            <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,8,12,0">
              <Button x:Name="BtnMin" Style="{StaticResource WinBtn}" Content="—"/>
              <Button x:Name="BtnClose" Style="{StaticResource WinBtn}" Content="✕"/>
            </StackPanel>
          </Grid>

          <!-- 1: приветствие -->
          <StackPanel x:Name="PageWelcome" Margin="40,62,40,32">
            <TextBlock Text="Установка Astral Macro" Foreground="White" FontSize="26" FontWeight="Bold"/>
            <TextBlock TextWrapping="Wrap" Foreground="#9C9AC9" FontSize="13.5" Margin="0,10,0,0" LineHeight="21"
                       Text="Установщик сам подготовит всё необходимое: файлы макроса, Python и нужные компоненты. Понадобится интернет, около 5 минут."/>
            <TextBlock Text="ПАПКА УСТАНОВКИ" Foreground="#5F5D90" FontSize="11" FontWeight="Bold" Margin="0,28,0,8"/>
            <Grid>
              <Grid.ColumnDefinitions><ColumnDefinition Width="*"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
              <TextBox x:Name="TxtPath" Grid.Column="0" VerticalContentAlignment="Center"/>
              <Button x:Name="BtnBrowse" Grid.Column="1" Style="{StaticResource Ghost}" Content="Обзор…" Margin="10,0,0,0"/>
            </Grid>
            <StackPanel Margin="0,26,0,0">
              <CheckBox x:Name="ChkDesktop" Content="Ярлык на рабочем столе" IsChecked="True"/>
              <CheckBox x:Name="ChkStart" Content="Ярлык в меню «Пуск»" IsChecked="True"/>
            </StackPanel>
            <Button x:Name="BtnInstall" Style="{StaticResource Pill}" Content="Установить" HorizontalAlignment="Left" Margin="0,22,0,0"/>
          </StackPanel>

          <!-- 2: установка -->
          <StackPanel x:Name="PageInstall" Margin="40,62,40,32" Visibility="Collapsed">
            <TextBlock Text="Устанавливаю…" Foreground="White" FontSize="26" FontWeight="Bold"/>
            <TextBlock x:Name="LogLine" Text="Подготовка" Foreground="#9C9AC9" FontSize="13" Margin="0,10,0,0" TextTrimming="CharacterEllipsis"/>
            <Grid Margin="0,26,0,0">
              <ProgressBar x:Name="Bar" Value="0"/>
            </Grid>
            <TextBlock x:Name="TxtPct" Text="0%" Foreground="#5F5D90" FontSize="11" HorizontalAlignment="Right" Margin="0,6,0,0"/>
            <StackPanel Margin="0,18,0,0">
              <StackPanel Orientation="Horizontal" Margin="0,0,0,14">
                <TextBlock x:Name="G1" Text="○" Foreground="#5F5D90" FontSize="16" Width="28"/>
                <TextBlock x:Name="T1" Text="Копирую файлы" Foreground="#9C9AC9" FontSize="14"/>
              </StackPanel>
              <StackPanel Orientation="Horizontal" Margin="0,0,0,14">
                <TextBlock x:Name="G2" Text="○" Foreground="#5F5D90" FontSize="16" Width="28"/>
                <TextBlock x:Name="T2" Text="Проверяю Python" Foreground="#9C9AC9" FontSize="14"/>
              </StackPanel>
              <StackPanel Orientation="Horizontal" Margin="0,0,0,14">
                <TextBlock x:Name="G3" Text="○" Foreground="#5F5D90" FontSize="16" Width="28"/>
                <TextBlock x:Name="T3" Text="Ставлю компоненты (opencv, numpy, OCR)" Foreground="#9C9AC9" FontSize="14"/>
              </StackPanel>
              <StackPanel Orientation="Horizontal">
                <TextBlock x:Name="G4" Text="○" Foreground="#5F5D90" FontSize="16" Width="28"/>
                <TextBlock x:Name="T4" Text="Создаю ярлыки" Foreground="#9C9AC9" FontSize="14"/>
              </StackPanel>
            </StackPanel>
          </StackPanel>

          <!-- 3: готово -->
          <StackPanel x:Name="PageDone" Margin="40,62,40,32" Visibility="Collapsed">
            <TextBlock Text="Готово ✦" Foreground="White" FontSize="30" FontWeight="Bold"/>
            <TextBlock x:Name="DoneText" TextWrapping="Wrap" Foreground="#9C9AC9" FontSize="13.5" Margin="0,12,0,0" LineHeight="21"/>
            <TextBlock TextWrapping="Wrap" Foreground="#9C9AC9" FontSize="13" Margin="0,18,0,0" LineHeight="20"
                       Text="Запусти Astral Macro ярлыком, выбери режим Summer или Mist и нажми «Запустить». Нужны все функции — переключись на Dev в правом верхнем углу."/>
            <StackPanel Orientation="Horizontal" Margin="0,32,0,0">
              <Button x:Name="BtnLaunch" Style="{StaticResource Pill}" Content="Запустить Astral Macro"/>
              <Button x:Name="BtnDone" Style="{StaticResource Ghost}" Content="Закрыть" Margin="12,0,0,0"/>
            </StackPanel>
          </StackPanel>

          <!-- 4: ошибка -->
          <StackPanel x:Name="PageError" Margin="40,62,40,32" Visibility="Collapsed">
            <TextBlock Text="Не получилось" Foreground="#F87171" FontSize="26" FontWeight="Bold"/>
            <TextBlock x:Name="TxtErr" TextWrapping="Wrap" Foreground="#C9C7F0" FontSize="13" Margin="0,14,0,0" LineHeight="20"/>
            <TextBlock x:Name="TxtErrLog" TextWrapping="Wrap" Foreground="#5F5D90" FontSize="11.5" Margin="0,14,0,0"/>
            <StackPanel Orientation="Horizontal" Margin="0,26,0,0">
              <Button x:Name="BtnRetry" Style="{StaticResource Pill}" Content="Повторить"/>
              <Button x:Name="BtnErrClose" Style="{StaticResource Ghost}" Content="Закрыть" Margin="12,0,0,0"/>
            </StackPanel>
          </StackPanel>
        </Grid>
      </Grid>
    </Border>
  </Grid>
</Window>
'@

function Log-Line([string]$s) {
    try { Add-Content -LiteralPath $script:LogFile -Value ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $s) -Encoding UTF8 } catch { }
}

try {
    $reader = New-Object System.Xml.XmlNodeReader ([xml]$xaml)
    $win = [Windows.Markup.XamlReader]::Load($reader)
} catch {
    Log-Line ("XAML: " + $_.Exception.Message)
    [System.Windows.Forms.MessageBox]::Show("Не удалось открыть окно установщика.`n" + $_.Exception.Message, 'Astral Macro', 'OK', 'Error') | Out-Null
    exit 1
}

$ui = @{}
foreach ($name in 'Logo','VerText','Drag','BtnMin','BtnClose','PageWelcome','PageInstall','PageDone','PageError',
                  'TxtPath','BtnBrowse','ChkDesktop','ChkStart','BtnInstall','LogLine','Bar','TxtPct',
                  'G1','G2','G3','G4','T1','T2','T3','T4','DoneText','BtnLaunch','BtnDone',
                  'TxtErr','TxtErrLog','BtnRetry','BtnErrClose') {
    $ui[$name] = $win.FindName($name)
}

$ui.VerText.Text = "v$Version"
$ui.TxtPath.Text = $script:DefaultDir
try {
    $bmp = New-Object System.Windows.Media.Imaging.BitmapImage
    $bmp.BeginInit()
    $bmp.UriSource = New-Object System.Uri((Join-Path $Assets 'logo_256.png'))
    $bmp.CacheOption = 'OnLoad'
    $bmp.EndInit()
    $ui.Logo.Source = $bmp
    $icoBmp = New-Object System.Windows.Media.Imaging.BitmapImage
    $icoBmp.BeginInit()
    $icoBmp.UriSource = New-Object System.Uri((Join-Path $Assets 'logo_64.png'))
    $icoBmp.CacheOption = 'OnLoad'
    $icoBmp.EndInit()
    $win.Icon = $icoBmp
} catch { Log-Line ("logo: " + $_.Exception.Message) }

$brush = New-Object System.Windows.Media.BrushConverter
function Set-Step([int]$i, [string]$state) {
    $g = $ui["G$i"]; $t = $ui["T$i"]
    switch ($state) {
        'active' { $g.Text = '●'; $g.Foreground = $brush.ConvertFromString('#A78BFA'); $t.Foreground = $brush.ConvertFromString('#FFFFFF') }
        'done'   { $g.Text = '✓'; $g.Foreground = $brush.ConvertFromString('#34D399'); $t.Foreground = $brush.ConvertFromString('#C9C7F0') }
        'warn'   { $g.Text = '!'; $g.Foreground = $brush.ConvertFromString('#FBBF24'); $t.Foreground = $brush.ConvertFromString('#C9C7F0') }
        default  { $g.Text = '○'; $g.Foreground = $brush.ConvertFromString('#5F5D90'); $t.Foreground = $brush.ConvertFromString('#9C9AC9') }
    }
}

function Show-Page([string]$name) {
    foreach ($p in 'PageWelcome','PageInstall','PageDone','PageError') {
        $ui[$p].Visibility = if ($p -eq $name) { 'Visible' } else { 'Collapsed' }
    }
}

# ---------- фоновая работа ----------
$worker = {
    param($q, $payload, $dir, $opts)
    $ErrorActionPreference = 'Continue'
    $ProgressPreference = 'SilentlyContinue'
    $logFile = Join-Path $env:TEMP 'AstralMacro-Setup.log'
    function Send($t, $s, $v) {
        $q.Enqueue(@{ t = $t; s = $s; v = $v })
        if ($t -eq 'log') { try { Add-Content -LiteralPath $logFile -Value $s -Encoding UTF8 } catch { } }
    }
    function Test-Py([string]$exe) {
        if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { return $false }
        try {
            $out = & $exe -c "import sys, tkinter, venv; print('OK' if (3, 9) <= sys.version_info[:2] < (3, 13) else 'OLD')" 2>$null
            return (($out | Select-Object -First 1) -eq 'OK')
        } catch { return $false }
    }
    function Find-Python {
        $cands = New-Object System.Collections.ArrayList
        $py = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($py) {
            foreach ($pv in '-3.12', '-3.11', '-3.10') {
                try { $e = (& py.exe $pv -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1); if ($e) { [void]$cands.Add($e) } } catch { }
            }
        }
        foreach ($v in '312', '311', '310', '39') {
            [void]$cands.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"))
            [void]$cands.Add("C:\Program Files\Python$v\python.exe")
        }
        $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike '*WindowsApps*') { [void]$cands.Add($cmd.Source) }
        foreach ($c in $cands) { if (Test-Py $c) { return $c } }
        return $null
    }

    try {
        # --- 1. файлы ---
        Send 'step' '1' 'active'
        Send 'log' 'Копирую файлы…' 0
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $zip = [System.IO.Compression.ZipFile]::OpenRead($payload)
        try {
            $total = $zip.Entries.Count; $i = 0
            foreach ($e in $zip.Entries) {
                $i++
                if ($e.FullName.EndsWith('/')) { continue }
                $rel = $e.FullName.Replace('/', '\')
                $dest = Join-Path $dir $rel
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
                # код программы и ресурсы обновляем всегда, пользовательские данные не трогаем
                $always = ($e.FullName -eq 'AstralMacro.pyw') -or $e.FullName.StartsWith('.runtime/assets/') -or $e.FullName.StartsWith('.runtime/uninstall')
                if ($always -or -not (Test-Path -LiteralPath $dest)) {
                    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dest, $true)
                }
                if ($i % 10 -eq 0) { Send 'pct' '' ([int](25 * $i / $total)) }
            }
        } finally { $zip.Dispose() }
        & attrib.exe +h (Join-Path $dir '.runtime') | Out-Null
        Send 'pct' '' 25
        Send 'step' '1' 'done'

        # --- 2. Python ---
        Send 'step' '2' 'active'
        Send 'log' 'Ищу Python…' 0
        $py = Find-Python
        if (-not $py) {
            Send 'log' 'Python не найден, скачиваю Python 3.12 (около 25 МБ)…' 0
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            $inst = Join-Path $env:TEMP 'python-3.12.8-amd64.exe'
            (New-Object System.Net.WebClient).DownloadFile('https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe', $inst)
            Send 'pct' '' 38
            Send 'log' 'Устанавливаю Python (без прав администратора)…' 0
            $p = Start-Process -FilePath $inst -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_launcher=0',
                'Include_test=0', 'Include_doc=0', 'Shortcuts=0', 'Include_tcltk=1' -Wait -PassThru
            Remove-Item -LiteralPath $inst -Force -ErrorAction SilentlyContinue
            $py = Find-Python
            if (-not $py) { throw "Не удалось установить Python (код $($p.ExitCode))." }
        }
        Send 'log' "Python: $py" 0
        Send 'pct' '' 45
        Send 'step' '2' 'done'

        # --- 3. окружение и компоненты ---
        Send 'step' '3' 'active'
        $venv = Join-Path $dir '.runtime\venv'
        $vpy = Join-Path $venv 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $vpy)) {
            Send 'log' 'Создаю окружение…' 0
            & $py -m venv $venv 2>&1 | ForEach-Object { Send 'log' "$_" 0 }
            if (-not (Test-Path -LiteralPath $vpy)) { throw 'Не удалось создать окружение Python.' }
        }
        Send 'pct' '' 52
        Send 'log' 'Обновляю pip…' 0
        & $vpy -m pip install --upgrade pip --disable-pip-version-check -q 2>&1 | ForEach-Object { Send 'log' "$_" 0 }
        Send 'log' 'Ставлю opencv и numpy…' 0
        $pct = 55
        & $vpy -m pip install --disable-pip-version-check opencv-python numpy 2>&1 | ForEach-Object {
            if ($pct -lt 78) { $pct++ }
            Send 'pct' '' $pct
            Send 'log' "$_" 0
        }
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить opencv и numpy. Проверь интернет и запусти установщик ещё раз.' }
        Send 'pct' '' 80
        Send 'log' 'Ставлю распознавание капчи (может занять пару минут)…' 0
        & $vpy -m pip install --disable-pip-version-check rapidocr_onnxruntime 2>&1 | ForEach-Object {
            if ($pct -lt 94) { $pct++ }
            Send 'pct' '' $pct
            Send 'log' "$_" 0
        }
        $ocrOk = ($LASTEXITCODE -eq 0)
        & $vpy -c "import cv2, numpy, tkinter" 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Компоненты установились с ошибкой (opencv/tkinter). Запусти установщик ещё раз.' }
        Send 'pct' '' 95
        Send 'step' '3' $(if ($ocrOk) { 'done' } else { 'warn' })

        # --- 4. ярлыки и запись об установке ---
        Send 'step' '4' 'active'
        Send 'log' 'Создаю ярлыки…' 0
        $pyw = Join-Path $venv 'Scripts\pythonw.exe'
        $main = Join-Path $dir 'AstralMacro.pyw'
        $ico = Join-Path $dir '.runtime\assets\astral.ico'
        $sh = New-Object -ComObject WScript.Shell
        function New-Link([string]$path) {
            $l = $sh.CreateShortcut($path)
            $l.TargetPath = $pyw
            $l.Arguments = '"' + $main + '"'
            $l.WorkingDirectory = $dir
            $l.IconLocation = $ico
            $l.Description = 'Astral Macro'
            $l.Save()
        }
        if ($opts.Desktop) { New-Link (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Astral Macro.lnk') }
        if ($opts.Start) {
            $sm = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
            New-Link (Join-Path $sm 'Astral Macro.lnk')
        }
        $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AstralMacro'
        New-Item -Path $key -Force | Out-Null
        $un = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $dir '.runtime\uninstall.ps1') + '"'
        Set-ItemProperty -Path $key -Name DisplayName -Value 'Astral Macro'
        Set-ItemProperty -Path $key -Name DisplayVersion -Value $opts.Version
        Set-ItemProperty -Path $key -Name Publisher -Value 'Astral'
        Set-ItemProperty -Path $key -Name InstallLocation -Value $dir
        Set-ItemProperty -Path $key -Name DisplayIcon -Value $ico
        Set-ItemProperty -Path $key -Name UninstallString -Value $un
        Set-ItemProperty -Path $key -Name NoModify -Value 1 -Type DWord
        Set-ItemProperty -Path $key -Name NoRepair -Value 1 -Type DWord
        # файлы .astral открываются двойным кликом (импорт конфига)
        $cls = 'HKCU:\Software\Classes'
        New-Item -Path "$cls\.astral" -Value 'AstralMacro.Config' -Force | Out-Null
        New-Item -Path "$cls\AstralMacro.Config" -Value 'Конфиг Astral Macro' -Force | Out-Null
        New-Item -Path "$cls\AstralMacro.Config\DefaultIcon" -Value $ico -Force | Out-Null
        New-Item -Path "$cls\AstralMacro.Config\shell\open\command" -Value ('"' + $pyw + '" "' + $main + '" "%1"') -Force | Out-Null
        Send 'pct' '' 100
        Send 'step' '4' 'done'
        Send 'done' $dir $ocrOk
    } catch {
        Send 'log' ('ОШИБКА: ' + $_.Exception.Message) 0
        Send 'error' $_.Exception.Message 0
    }
}

$script:queue = [System.Collections.Queue]::Synchronized((New-Object System.Collections.Queue))
$script:installDir = $null
$script:installing = $false

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(80)
$timer.Add_Tick({
    while ($script:queue.Count -gt 0) {
        $m = $script:queue.Dequeue()
        switch ($m.t) {
            'step' { Set-Step ([int]$m.s) $m.v }
            'log'  { $ui.LogLine.Text = [string]$m.s }
            'pct'  { $ui.Bar.Value = [double]$m.v; $ui.TxtPct.Text = ("{0}%" -f [int]$m.v) }
            'done' {
                $script:installing = $false
                $script:installDir = $m.s
                $txt = "Astral Macro установлен в:`n" + $m.s
                if (-not $m.v) { $txt += "`n`nРаспознавание капчи не установилось — всё остальное работает. Его можно доустановить, запустив установщик ещё раз." }
                $ui.DoneText.Text = $txt
                Show-Page 'PageDone'
            }
            'error' {
                $script:installing = $false
                $ui.TxtErr.Text = [string]$m.s
                $ui.TxtErrLog.Text = "Подробный журнал: $script:LogFile"
                Show-Page 'PageError'
            }
        }
    }
})
$timer.Start()

function Start-Install {
    $dir = $ui.TxtPath.Text.Trim()
    if (-not $dir) { return }
    if (-not [System.IO.Path]::IsPathRooted($dir)) {
        [System.Windows.Forms.MessageBox]::Show('Укажи полный путь к папке, например C:\Astral Macro', 'Astral Macro', 'OK', 'Warning') | Out-Null
        return
    }
    foreach ($i in 1..4) { Set-Step $i 'idle' }
    $ui.Bar.Value = 0; $ui.TxtPct.Text = '0%'; $ui.LogLine.Text = 'Подготовка'
    Show-Page 'PageInstall'
    $script:installing = $true
    $opts = @{ Desktop = [bool]$ui.ChkDesktop.IsChecked; Start = [bool]$ui.ChkStart.IsChecked; Version = $Version }
    $rs = [runspacefactory]::CreateRunspace()
    $rs.ApartmentState = 'STA'
    $rs.Open()
    $script:ps = [powershell]::Create()
    $script:ps.Runspace = $rs
    [void]$script:ps.AddScript($worker).AddArgument($script:queue).AddArgument($Payload).AddArgument($dir).AddArgument($opts)
    [void]$script:ps.BeginInvoke()
}

function Close-Window {
    if ($script:installing) {
        $r = [System.Windows.Forms.MessageBox]::Show('Установка ещё идёт. Прервать?', 'Astral Macro', 'YesNo', 'Question')
        if ($r -ne 'Yes') { return }
    }
    $win.Close()
}

$ui.BtnInstall.Add_Click({ Start-Install })
$ui.BtnRetry.Add_Click({ Start-Install })
$ui.BtnBrowse.Add_Click({
    $d = New-Object System.Windows.Forms.FolderBrowserDialog
    $d.Description = 'Выбери папку для Astral Macro'
    if ($d.ShowDialog() -eq 'OK') { $ui.TxtPath.Text = Join-Path $d.SelectedPath 'Astral Macro' }
})
$ui.BtnClose.Add_Click({ Close-Window })
$ui.BtnMin.Add_Click({ $win.WindowState = 'Minimized' })
$ui.BtnDone.Add_Click({ Close-Window })
$ui.BtnErrClose.Add_Click({ Close-Window })
$ui.BtnLaunch.Add_Click({
    try {
        $dir = $script:installDir
        $pyw = Join-Path $dir '.runtime\venv\Scripts\pythonw.exe'
        Start-Process -FilePath $pyw -ArgumentList ('"' + (Join-Path $dir 'AstralMacro.pyw') + '"') -WorkingDirectory $dir
    } catch { Log-Line ("launch: " + $_.Exception.Message) }
    $win.Close()
})
$ui.Drag.Add_MouseLeftButtonDown({ try { $win.DragMove() } catch { } })
$win.FindName('LeftPanel').Add_MouseLeftButtonDown({ try { $win.DragMove() } catch { } })

Log-Line "Установщик запущен, версия $Version"
[void]$win.ShowDialog()
$timer.Stop()
