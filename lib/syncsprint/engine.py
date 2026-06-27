# -*- coding: utf-8 -*-
"""The Sync Sprint game window.

Runs entirely on its own STA thread with its own WPF Dispatcher (see
launcher.run on threading). After launch it is pure .NET/WPF: a 60 fps
DispatcherTimer drives movement, particles, scoring and the combo juice.
It makes ZERO Revit API calls -- sync completion is detected by polling an
AppDomain string flag set by the doc-synced hook.

Focus etiquette: the window opens with ShowActivated=False so it never
steals focus from Revit's own sync/conflict dialogs, and it auto-pauses
whenever another window takes focus.
"""

import os
import math
import random

import clr
clr.AddReference("PresentationFramework")
clr.AddReference("PresentationCore")
clr.AddReference("WindowsBase")
clr.AddReference("System.Xaml")

from System import TimeSpan, Uri, UriKind
from System.Diagnostics import Stopwatch
from System.Windows import (Visibility, Thickness, FontWeights,
                            HorizontalAlignment, VerticalAlignment,
                            TextWrapping, TextTrimming, CornerRadius, Point)
from System.Windows.Controls import Canvas, TextBlock, StackPanel, Orientation
from System.Windows.Controls import Border
from System.Windows.Shapes import Ellipse, Rectangle
from System.Windows.Input import Key, ModifierKeys
from System.Windows.Markup import XamlReader
from System.Windows.Media import (SolidColorBrush, Color, Colors,
                                  ScaleTransform, TranslateTransform,
                                  MediaPlayer)
from System.Windows.Media.Effects import DropShadowEffect
from System.Windows.Threading import (DispatcherTimer, Dispatcher,
                                      DispatcherPriority)

from syncsprint import data, launcher

# ---------------------------------------------------------------------------
# Tuning
# ---------------------------------------------------------------------------
TARGET_W, TARGET_H = 190.0, 84.0
HIT_X = 120.0                 # hit line x on the field canvas
PERFECT_PX, GOOD_PX = 30.0, 80.0
MISS_PX = 70.0                # this far past the line = timeout miss
BASE_SPEED, MAX_SPEED = 150.0, 430.0
BASE_SPAWN, MIN_SPAWN = 2.7, 1.0
RAMP_EVERY = 15.0             # seconds per difficulty step
MAX_TARGETS = 6
SCORE_PERFECT, SCORE_GOOD, SCORE_OK = 300, 150, 50

# Difficulty presets (slider on the start screen). "speed"/"spawn" scale
# the base tempo, "ramp" is seconds per difficulty step, "window" scales
# the timing-judgement bands, "score" scales points so harder runs pay more.
DIFFICULTIES = [
    {"name": "ROOKIE", "speed": 0.65, "spawn": 1.50, "ramp": 20.0,
     "window": 1.35, "score": 0.6},
    {"name": "EASY",   "speed": 0.85, "spawn": 1.20, "ramp": 17.0,
     "window": 1.15, "score": 0.8},
    {"name": "NORMAL", "speed": 1.00, "spawn": 1.00, "ramp": 15.0,
     "window": 1.00, "score": 1.0},
    {"name": "HARD",   "speed": 1.25, "spawn": 0.80, "ramp": 12.0,
     "window": 0.90, "score": 1.3},
    {"name": "PRO",    "speed": 1.55, "spawn": 0.62, "ramp": 10.0,
     "window": 0.80, "score": 1.6},
]

CATEGORY_COLORS = {
    "Architecture": "#4FC3F7", "Annotate": "#FFD54F", "Modify": "#FF8A65",
    "View": "#AED581", "Datum": "#BA68C8", "Navigation": "#4DB6AC",
    "Window": "#90A4AE", "Structure": "#F06292", "Analyze": "#7986CB",
}
DEFAULT_CAT_COLOR = "#B0BEC5"
ACCENT = "#59B7FF"
JUDGE_STYLE = {"PERFECT": "#FFD700", "GOOD": "#59B7FF",
               "OK": "#9DB2CC", "MISS": "#FF5252"}


def _color(hexval):
    h = hexval.lstrip("#")
    if len(h) == 8:
        return Color.FromArgb(int(h[0:2], 16), int(h[2:4], 16),
                              int(h[4:6], 16), int(h[6:8], 16))
    return Color.FromRgb(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _brush(hexval):
    b = SolidColorBrush(_color(hexval))
    b.Freeze()
    return b


def _fmt_time(seconds):
    seconds = max(0, int(seconds))
    return "{0}:{1:02d}".format(seconds // 60, seconds % 60)


# letter keys + digit row + numpad -> typed character
KEYMAP = {}
for _i in range(26):
    KEYMAP[int(Key.A) + _i] = chr(ord("A") + _i)
for _i in range(10):
    KEYMAP[int(Key.D0) + _i] = str(_i)
    KEYMAP[int(Key.NumPad0) + _i] = str(_i)


GAME_XAML = u"""
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Synchronizing with Central..." Width="980" Height="560"
        WindowStartupLocation="CenterScreen" ResizeMode="CanMinimize"
        ShowActivated="False" ShowInTaskbar="True"
        Background="#FF10141C" FontFamily="Segoe UI"
        UseLayoutRounding="True" TextOptions.TextFormattingMode="Display">
  <Window.Resources>
    <Style TargetType="{x:Type Button}">
      <Setter Property="Background" Value="#FF1E2736"/>
      <Setter Property="Foreground" Value="#FFE8EEF6"/>
      <Setter Property="BorderBrush" Value="#FF3A4A63"/>
      <Setter Property="Padding" Value="16,8"/>
      <Setter Property="Margin" Value="6,0"/>
      <Setter Property="FontSize" Value="14"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="{x:Type Button}">
            <Border Background="{TemplateBinding Background}"
                    BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="1" CornerRadius="6">
              <ContentPresenter Margin="{TemplateBinding Padding}"
                                HorizontalAlignment="Center"
                                VerticalAlignment="Center"/>
            </Border>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
      <Style.Triggers>
        <Trigger Property="IsMouseOver" Value="True">
          <Setter Property="Background" Value="#FF2B3B55"/>
          <Setter Property="BorderBrush" Value="#FF59B7FF"/>
        </Trigger>
        <Trigger Property="IsPressed" Value="True">
          <Setter Property="Background" Value="#FF34507A"/>
        </Trigger>
      </Style.Triggers>
    </Style>
    <Style TargetType="{x:Type CheckBox}">
      <Setter Property="Foreground" Value="#FF9DB2CC"/>
      <Setter Property="FontSize" Value="12"/>
    </Style>
  </Window.Resources>

  <Grid x:Name="root_grid">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*"/>
      <RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>

    <!-- header: the sync framing -->
    <StackPanel Grid.Row="0" Margin="16,12,16,4">
      <DockPanel>
        <TextBlock x:Name="clock_label" DockPanel.Dock="Right" Text="0:00"
                   Foreground="#FF9DB2CC" FontSize="13"/>
        <TextBlock x:Name="sync_label" Text="Synchronizing with Central..."
                   Foreground="#FF9DB2CC" FontSize="13"/>
      </DockPanel>
      <ProgressBar x:Name="sync_bar" Height="6" Margin="0,7,0,0"
                   IsIndeterminate="True" BorderThickness="0"
                   Background="#FF1E2736" Foreground="#FF59B7FF"/>
    </StackPanel>

    <!-- play field -->
    <Border Grid.Row="1" Margin="16,6,16,4" Background="#FF141A26"
            CornerRadius="8" ClipToBounds="True">
      <Canvas x:Name="field" ClipToBounds="True"/>
    </Border>

    <!-- HUD -->
    <Grid Grid.Row="2" Margin="16,4,16,12">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>
      <StackPanel Grid.Column="0">
        <TextBlock Text="SCORE" Foreground="#FF5A6B85" FontSize="11"/>
        <TextBlock x:Name="score_label" Text="0" Foreground="#FFE8EEF6"
                   FontSize="30" FontWeight="Black"/>
      </StackPanel>
      <StackPanel Grid.Column="1" HorizontalAlignment="Center">
        <TextBlock Text="COMBO" Foreground="#FF5A6B85" FontSize="11"
                   HorizontalAlignment="Center"/>
        <TextBlock x:Name="combo_label" Text="0x" Foreground="#FFE8EEF6"
                   FontSize="34" FontWeight="Black"
                   RenderTransformOrigin="0.5,0.5" HorizontalAlignment="Center">
          <TextBlock.RenderTransform>
            <ScaleTransform x:Name="combo_scale" ScaleX="1" ScaleY="1"/>
          </TextBlock.RenderTransform>
        </TextBlock>
      </StackPanel>
      <StackPanel Grid.Column="2" HorizontalAlignment="Right">
        <TextBlock Text="ACCURACY" Foreground="#FF5A6B85" FontSize="11"
                   HorizontalAlignment="Right"/>
        <TextBlock x:Name="acc_label" Text="--" Foreground="#FFE8EEF6"
                   FontSize="30" FontWeight="Black" HorizontalAlignment="Right"/>
      </StackPanel>
    </Grid>

    <!-- full-window flash layers (juice) -->
    <Border x:Name="flash_accent" Grid.RowSpan="3" Background="#FF59B7FF"
            Opacity="0" IsHitTestVisible="False"/>
    <Border x:Name="flash_red" Grid.RowSpan="3" Background="#FFFF5252"
            Opacity="0" IsHitTestVisible="False"/>

    <!-- READY overlay -->
    <Border x:Name="overlay_ready" Grid.RowSpan="3" Background="#E60E1219">
      <StackPanel HorizontalAlignment="Center" VerticalAlignment="Center"
                  MaxWidth="600">
        <TextBlock Text="SYNC SPRINT" FontSize="42" FontWeight="Black"
                   Foreground="#FF59B7FF" HorizontalAlignment="Center"/>
        <TextBlock Text="type the Revit shortcut before the command hits the line"
                   Foreground="#FF9DB2CC" FontSize="13"
                   HorizontalAlignment="Center" Margin="0,2,0,0"/>
        <TextBlock x:Name="ready_sub" Foreground="#FFE8EEF6" FontSize="15"
                   TextWrapping="Wrap" TextAlignment="Center"
                   Margin="0,22,0,0"/>
        <StackPanel x:Name="duration_panel" Orientation="Horizontal"
                    HorizontalAlignment="Center" Margin="0,16,0,0">
          <Button x:Name="btn_d30" Content="30 s"/>
          <Button x:Name="btn_d60" Content="1 min"/>
          <Button x:Name="btn_d180" Content="3 min"/>
          <Button x:Name="btn_dinf" Content="Endless"/>
        </StackPanel>
        <StackPanel Width="300" HorizontalAlignment="Center" Margin="0,16,0,0">
          <DockPanel>
            <TextBlock Text="DIFFICULTY" Foreground="#FF5A6B85" FontSize="11"/>
            <TextBlock x:Name="diff_label" Text="NORMAL" DockPanel.Dock="Right"
                       Foreground="#FF59B7FF" FontSize="11" FontWeight="Bold"/>
          </DockPanel>
          <Slider x:Name="diff_slider" Minimum="0" Maximum="4" Value="2"
                  TickFrequency="1" IsSnapToTickEnabled="True"
                  TickPlacement="BottomRight" Margin="0,4,0,0"/>
        </StackPanel>
        <TextBlock x:Name="ready_hint" Foreground="#FF5A6B85" FontSize="12"
                   HorizontalAlignment="Center" Margin="0,14,0,0"
                   TextWrapping="Wrap" TextAlignment="Center"/>
        <TextBlock x:Name="source_note" Foreground="#FF5A6B85" FontSize="11"
                   HorizontalAlignment="Center" Margin="0,18,0,0"/>
        <StackPanel Orientation="Horizontal" HorizontalAlignment="Center"
                    Margin="0,10,0,0">
          <CheckBox x:Name="chk_auto"
                    Content="Auto-launch on Synchronize with Central"/>
          <CheckBox x:Name="chk_mute" Content="Mute" Margin="20,0,0,0"/>
        </StackPanel>
      </StackPanel>
    </Border>

    <!-- PAUSE overlay -->
    <Border x:Name="overlay_pause" Grid.RowSpan="3" Background="#B30E1219"
            Visibility="Collapsed">
      <StackPanel HorizontalAlignment="Center" VerticalAlignment="Center">
        <TextBlock Text="PAUSED" FontSize="34" FontWeight="Black"
                   Foreground="#FFE8EEF6" HorizontalAlignment="Center"/>
        <TextBlock x:Name="pause_sub" FontSize="13" Foreground="#FF9DB2CC"
                   HorizontalAlignment="Center" Margin="0,8,0,0"
                   Text="Auto-paused so Revit's dialogs win. Click here, then press any key."/>
      </StackPanel>
    </Border>

    <!-- SUMMARY overlay -->
    <Border x:Name="overlay_summary" Grid.RowSpan="3" Background="#F00E1219"
            Visibility="Collapsed">
      <StackPanel HorizontalAlignment="Center" VerticalAlignment="Center"
                  MaxWidth="640">
        <TextBlock x:Name="sum_title" Text="RUN COMPLETE" FontSize="30"
                   FontWeight="Black" Foreground="#FFE8EEF6"
                   HorizontalAlignment="Center"/>
        <TextBlock x:Name="sum_record" Text="NEW HIGH SCORE"
                   FontSize="17" FontWeight="Black" Foreground="#FFFFD700"
                   HorizontalAlignment="Center" Margin="0,6,0,0"
                   Visibility="Collapsed"/>
        <Grid Margin="0,20,0,0" HorizontalAlignment="Center">
          <Grid.ColumnDefinitions>
            <ColumnDefinition Width="170"/>
            <ColumnDefinition Width="170"/>
            <ColumnDefinition Width="170"/>
          </Grid.ColumnDefinitions>
          <StackPanel Grid.Column="0" HorizontalAlignment="Center">
            <TextBlock Text="SCORE" Foreground="#FF5A6B85" FontSize="11"
                       HorizontalAlignment="Center"/>
            <TextBlock x:Name="sum_score" Foreground="#FF59B7FF" FontSize="34"
                       FontWeight="Black" HorizontalAlignment="Center"/>
          </StackPanel>
          <StackPanel Grid.Column="1" HorizontalAlignment="Center">
            <TextBlock Text="MAX COMBO" Foreground="#FF5A6B85" FontSize="11"
                       HorizontalAlignment="Center"/>
            <TextBlock x:Name="sum_combo" Foreground="#FFFFB74D" FontSize="34"
                       FontWeight="Black" HorizontalAlignment="Center"/>
          </StackPanel>
          <StackPanel Grid.Column="2" HorizontalAlignment="Center">
            <TextBlock Text="ACCURACY" Foreground="#FF5A6B85" FontSize="11"
                       HorizontalAlignment="Center"/>
            <TextBlock x:Name="sum_acc" Foreground="#FFAED581" FontSize="34"
                       FontWeight="Black" HorizontalAlignment="Center"/>
          </StackPanel>
        </Grid>
        <TextBlock x:Name="weak_title" Text="WEAKEST SHORTCUTS THIS RUN"
                   Foreground="#FF5A6B85" FontSize="11"
                   HorizontalAlignment="Center" Margin="0,20,0,4"/>
        <StackPanel x:Name="weak_panel" HorizontalAlignment="Center"/>
        <StackPanel Orientation="Horizontal" HorizontalAlignment="Center"
                    Margin="0,24,0,0">
          <Button x:Name="btn_again" Content="Practice again"/>
          <Button x:Name="btn_close" Content="Close"/>
        </StackPanel>
      </StackPanel>
    </Border>
  </Grid>
</Window>
"""


# ---------------------------------------------------------------------------
# Audio (tiny bundled wavs via MediaPlayer pools; never throws into the game)
# ---------------------------------------------------------------------------
class SoundBank(object):
    POOLED = {"key": 3, "hit": 3, "perfect": 2}
    SINGLES = ["miss", "combo", "start", "end", "record"]

    def __init__(self, muted):
        self.muted = muted
        self._pools = {}
        folder = os.path.join(os.path.dirname(__file__), "sounds")
        names = list(self.POOLED.keys()) + self.SINGLES
        for name in names:
            path = os.path.join(folder, name + ".wav")
            count = self.POOLED.get(name, 1)
            players = []
            for _ in range(count):
                try:
                    p = MediaPlayer()
                    p.Open(Uri(path, UriKind.Absolute))
                    p.Volume = 0.55
                    players.append(p)
                except Exception:
                    pass
            self._pools[name] = {"players": players, "idx": 0}

    def play(self, name):
        if self.muted:
            return
        pool = self._pools.get(name)
        if not pool or not pool["players"]:
            return
        try:
            p = pool["players"][pool["idx"] % len(pool["players"])]
            pool["idx"] += 1
            p.Stop()
            p.Position = TimeSpan.Zero
            p.Play()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Field objects
# ---------------------------------------------------------------------------
class Target(object):
    def __init__(self, item, x):
        self.item = item
        self.alias = item["alias"]
        self.x = x
        self.typed = 0
        cat_color = CATEGORY_COLORS.get(item["category"], DEFAULT_CAT_COLOR)

        self.ui = Border()
        self.ui.Width = TARGET_W
        self.ui.Height = TARGET_H
        self.ui.CornerRadius = CornerRadius(10)
        self.ui.Background = _brush("#FF1B2435")
        self.ui.BorderBrush = _brush(cat_color)
        self.ui.BorderThickness = Thickness(2)
        self.ui.RenderTransformOrigin = Point(0.5, 0.5)
        self.scale = ScaleTransform(1.0, 1.0)
        self.ui.RenderTransform = self.scale

        panel = StackPanel()
        panel.VerticalAlignment = VerticalAlignment.Center

        name_tb = TextBlock()
        name_tb.Text = item["command"]
        name_tb.Foreground = _brush("#FFC9D6E8")
        name_tb.FontSize = 13.0
        name_tb.TextWrapping = TextWrapping.NoWrap
        name_tb.TextTrimming = TextTrimming.CharacterEllipsis
        name_tb.HorizontalAlignment = HorizontalAlignment.Center
        name_tb.Margin = Thickness(8, 0, 8, 2)
        panel.Children.Add(name_tb)

        alias_row = StackPanel()
        alias_row.Orientation = Orientation.Horizontal
        alias_row.HorizontalAlignment = HorizontalAlignment.Center
        self.tb_done = TextBlock()
        self.tb_done.Text = ""
        self.tb_done.Foreground = _brush(ACCENT)
        self.tb_done.FontSize = 30.0
        self.tb_done.FontWeight = FontWeights.Black
        self.tb_rest = TextBlock()
        self.tb_rest.Text = self.alias
        self.tb_rest.Foreground = _brush("#FFE8EEF6")
        self.tb_rest.FontSize = 30.0
        self.tb_rest.FontWeight = FontWeights.Black
        alias_row.Children.Add(self.tb_done)
        alias_row.Children.Add(self.tb_rest)
        panel.Children.Add(alias_row)

        self.ui.Child = panel

    def center(self):
        return self.x + TARGET_W / 2.0

    def refresh_alias(self):
        self.tb_done.Text = self.alias[:self.typed]
        self.tb_rest.Text = self.alias[self.typed:]

    def set_current(self, is_current):
        if is_current:
            self.scale.ScaleX = self.scale.ScaleY = 1.12
            glow = DropShadowEffect()
            glow.Color = _color(ACCENT)
            glow.BlurRadius = 18.0
            glow.ShadowDepth = 0.0
            glow.Opacity = 0.85
            self.ui.Effect = glow
        else:
            self.scale.ScaleX = self.scale.ScaleY = 1.0
            self.ui.Effect = None


# ---------------------------------------------------------------------------
# The game
# ---------------------------------------------------------------------------
class Game(object):
    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["mode"]                 # "sync" | "practice"
        self.pool = cfg["pool"]
        self.stats = cfg["stats"]
        self.sync_seq = cfg["sync_seq"]
        self.sounds = SoundBank(self.stats["settings"].get("muted", False))

        self.window = XamlReader.Parse(GAME_XAML)
        for name in ("sync_label clock_label sync_bar field score_label "
                     "combo_label combo_scale acc_label flash_accent "
                     "flash_red overlay_ready ready_sub duration_panel "
                     "btn_d30 btn_d60 btn_d180 btn_dinf ready_hint "
                     "diff_slider diff_label "
                     "source_note chk_auto chk_mute overlay_pause pause_sub "
                     "overlay_summary sum_title sum_record sum_score "
                     "sum_combo sum_acc weak_title weak_panel btn_again "
                     "btn_close").split():
            setattr(self, name, self.window.FindName(name))

        # world state
        self.state = "READY"      # READY | PLAYING | SUMMARY
        self.paused = False
        self.targets = []
        self.particles = []
        self.floats = []
        self.score = 0
        self.disp_score = 0.0
        self.combo = 0
        self.max_combo = 0
        self.hits = 0
        self.misses = 0
        self.run_stats = {}       # alias -> [hit, miss]
        self.last_alias = None
        self.elapsed = 0.0
        self.duration = None      # practice seconds, None = endless/sync
        self.next_spawn = 0.6
        self.combo_pop = 0.0
        self.shake_t = 0.0
        self.shake_amp = 0.0
        self.sync_done = False
        self.new_record = False
        self.fw, self.fh = 900.0, 320.0
        self.field_tt = TranslateTransform(0.0, 0.0)
        self.field.RenderTransform = self.field_tt
        self._rand = random.Random()
        diff_idx = min(4, max(0, int(
            self.stats["settings"].get("difficulty", 2))))
        self.diff = DIFFICULTIES[diff_idx]

        self._wire()
        self._apply_mode_ui()

        # surface above the (blocked) Revit window without stealing focus;
        # dropped back to the normal band after first render so Revit's own
        # sync/conflict dialogs can always come out on top of us
        self.window.Topmost = True
        self.window.ContentRendered += self._drop_topmost

        self.sw = Stopwatch.StartNew()
        self.last_t = 0.0
        self.timer = DispatcherTimer()
        self.timer.Interval = TimeSpan.FromMilliseconds(16)
        self.timer.Tick += self.on_tick
        self.timer.Start()

    # ---- setup ----
    def _wire(self):
        self.window.PreviewKeyDown += self.on_key
        self.window.MouseDown += self.on_mouse
        self.window.Deactivated += self.on_deactivated
        self.window.Loaded += self.on_loaded
        self.window.Closed += self.on_closed
        self.btn_d30.Click += lambda s, a: self.start_run(30)
        self.btn_d60.Click += lambda s, a: self.start_run(60)
        self.btn_d180.Click += lambda s, a: self.start_run(180)
        self.btn_dinf.Click += lambda s, a: self.start_run(None)
        self.btn_again.Click += self.on_again
        self.btn_close.Click += lambda s, a: self.window.Close()
        self.chk_auto.IsChecked = self.stats["settings"].get("auto_launch", True)
        self.chk_mute.IsChecked = self.stats["settings"].get("muted", False)
        self.chk_auto.Click += self.on_toggle_auto
        self.chk_mute.Click += self.on_toggle_mute
        self.diff_slider.Value = float(DIFFICULTIES.index(self.diff))
        self.diff_label.Text = self.diff["name"]
        self.diff_slider.ValueChanged += self.on_diff_changed

    def _drop_topmost(self, sender, args):
        self.window.Topmost = False

    def on_diff_changed(self, sender, args):
        idx = min(4, max(0, int(round(self.diff_slider.Value))))
        self.diff = DIFFICULTIES[idx]
        self.diff_label.Text = self.diff["name"]
        self.stats["settings"]["difficulty"] = idx
        data.save_stats(self.stats)

    def _apply_mode_ui(self):
        self.source_note.Text = u"Drilling {0} shortcuts from {1}".format(
            len(self.pool), self.cfg["source"])
        if self.mode == "sync":
            self.window.Title = "Synchronizing with Central..."
            self.sync_label.Text = "Synchronizing with Central..."
            self.sync_bar.IsIndeterminate = True
            self.duration_panel.Visibility = Visibility.Collapsed
            self.ready_sub.Text = (
                "Your sync is running. The game never touches Revit, so "
                "it can't slow the sync down.")
            self.ready_hint.Text = ("Click this window, then press any key "
                                    "to start. The run ends when the sync "
                                    "finishes. Esc ends early. Ctrl+M mutes.")
        else:
            self.window.Title = "Sync Sprint - Practice"
            self.sync_label.Text = "Practice"
            self.sync_bar.IsIndeterminate = False
            self.sync_bar.Value = 0
            self.duration_panel.Visibility = Visibility.Visible
            self.ready_sub.Text = "Pick a run length:"
            self.ready_hint.Text = ("Keys 1-4 pick a duration. "
                                    "Esc ends a run early. Ctrl+M mutes.")

    def on_loaded(self, sender, args):
        try:
            if self.field.ActualWidth > 100:
                self.fw = float(self.field.ActualWidth)
                self.fh = float(self.field.ActualHeight)
        except Exception:
            pass
        # hit line + zone ring
        line = Rectangle()
        line.Width = 3
        line.Height = self.fh
        line.Fill = _brush("#FF3A4A63")
        Canvas.SetLeft(line, HIT_X - 1.5)
        Canvas.SetTop(line, 0)
        self.field.Children.Add(line)
        ring = Ellipse()
        ring.Width = ring.Height = TARGET_H + 26
        ring.Stroke = _brush("#FF2E3D55")
        ring.StrokeThickness = 2
        Canvas.SetLeft(ring, HIT_X - (TARGET_H + 26) / 2.0)
        Canvas.SetTop(ring, self.lane_y() - 13)
        self.field.Children.Add(ring)

    def lane_y(self):
        return self.fh / 2.0 - TARGET_H / 2.0

    # ---- run lifecycle ----
    def start_run(self, duration):
        self.duration = duration
        self.state = "PLAYING"
        self.paused = False
        self.targets = []
        self.score = 0
        self.disp_score = 0.0
        self.combo = 0
        self.max_combo = 0
        self.hits = 0
        self.misses = 0
        self.run_stats = {}
        self.elapsed = 0.0
        self.next_spawn = 0.5
        self.overlay_ready.Visibility = Visibility.Collapsed
        self.overlay_summary.Visibility = Visibility.Collapsed
        self.refresh_hud()
        self.sounds.play("start")

    def end_run(self, reason):
        if self.state != "PLAYING":
            return
        self.state = "SUMMARY"
        for t in self.targets:
            self.field.Children.Remove(t.ui)
        self.targets = []

        # merge run stats into persistent stats
        aliases = self.stats.setdefault("aliases", {})
        for alias, hm in self.run_stats.items():
            rec = aliases.setdefault(alias, {"hit": 0, "miss": 0})
            rec["hit"] += hm[0]
            rec["miss"] += hm[1]
        self.stats["runs"] = self.stats.get("runs", 0) + 1
        self.new_record = self.score > self.stats.get("high_score", 0)
        if self.new_record and self.score > 0:
            self.stats["high_score"] = self.score
        data.save_stats(self.stats)

        # summary content
        titles = {"sync": "SYNC COMPLETE", "timer": "TIME!",
                  "user": "RUN ENDED"}
        self.sum_title.Text = u"{0}  ·  {1}".format(
            titles.get(reason, "RUN COMPLETE"), self.diff["name"])
        self.sum_score.Text = u"{0}".format(self.score)
        self.sum_combo.Text = u"{0}x".format(self.max_combo)
        self.sum_acc.Text = self.accuracy_text()
        self.sum_record.Visibility = (Visibility.Visible
                                      if (self.new_record and self.score > 0)
                                      else Visibility.Collapsed)
        self.weak_panel.Children.Clear()
        worst = sorted(((hm[1], alias) for alias, hm in self.run_stats.items()
                        if hm[1] > 0), reverse=True)[:3]
        self.weak_title.Visibility = (Visibility.Visible if worst
                                      else Visibility.Collapsed)
        for miss_count, alias in worst:
            cmd = next((i["command"] for i in self.pool
                        if i["alias"] == alias), "")
            row = TextBlock()
            row.Text = u"{0}   {1}   missed {2}x".format(alias, cmd,
                                                         miss_count)
            row.Foreground = _brush("#FFFF8A65")
            row.FontSize = 14.0
            row.HorizontalAlignment = HorizontalAlignment.Center
            self.weak_panel.Children.Add(row)
        self.overlay_summary.Visibility = Visibility.Visible
        self.sounds.play("record" if (self.new_record and self.score > 0)
                         else "end")
        if self.new_record and self.score > 0:
            self.flash_accent.Opacity = 0.30

    def on_again(self, sender, args):
        self.mode = "practice"
        self.state = "READY"
        self.overlay_summary.Visibility = Visibility.Collapsed
        self.overlay_ready.Visibility = Visibility.Visible
        self._apply_mode_ui()

    def on_closed(self, sender, args):
        try:
            self.timer.Stop()
        except Exception:
            pass
        try:
            if self.state == "PLAYING":
                # window closed mid-run: still bank the per-alias history
                aliases = self.stats.setdefault("aliases", {})
                for alias, hm in self.run_stats.items():
                    rec = aliases.setdefault(alias, {"hit": 0, "miss": 0})
                    rec["hit"] += hm[0]
                    rec["miss"] += hm[1]
                data.save_stats(self.stats)
        except Exception:
            pass
        Dispatcher.CurrentDispatcher.BeginInvokeShutdown(
            DispatcherPriority.Background)

    # ---- settings toggles ----
    def on_toggle_auto(self, sender, args):
        self.stats["settings"]["auto_launch"] = bool(self.chk_auto.IsChecked)
        data.save_stats(self.stats)

    def on_toggle_mute(self, sender, args):
        self.set_muted(bool(self.chk_mute.IsChecked))

    def set_muted(self, muted):
        self.sounds.muted = muted
        self.chk_mute.IsChecked = muted
        self.stats["settings"]["muted"] = muted
        data.save_stats(self.stats)

    # ---- input ----
    def on_key(self, sender, args):
        key_int = int(args.Key)
        if args.Key == Key.Escape:
            if self.state == "PLAYING":
                self.end_run("user")
            else:
                self.window.Close()
            args.Handled = True
            return
        # mute lives on Ctrl+M: every plain letter (incl. M) must stay
        # typeable -- MV, MM, MA, RM, CM... are real aliases
        if (args.Key == Key.M and
                (args.KeyboardDevice.Modifiers & ModifierKeys.Control)
                == ModifierKeys.Control):
            self.set_muted(not self.sounds.muted)
            args.Handled = True
            return
        if self.paused:
            self.paused = False
            self.overlay_pause.Visibility = Visibility.Collapsed
            args.Handled = True
            return
        if self.state == "READY":
            if self.mode == "sync":
                self.start_run(None)
                args.Handled = True
            else:
                digit = KEYMAP.get(key_int)
                picks = {"1": 30, "2": 60, "3": 180, "4": None}
                if digit in picks:
                    self.start_run(picks[digit])
                    args.Handled = True
            return
        if self.state != "PLAYING":
            return
        ch = KEYMAP.get(key_int)
        if ch is None or not self.targets:
            return
        self.type_char(ch)
        args.Handled = True

    def on_mouse(self, sender, args):
        if self.paused:
            self.paused = False
            self.overlay_pause.Visibility = Visibility.Collapsed

    def on_deactivated(self, sender, args):
        # never fight Revit's own sync/conflict dialogs
        if self.state == "PLAYING" and not self.paused:
            self.paused = True
            self.overlay_pause.Visibility = Visibility.Visible

    def type_char(self, ch):
        t = self.targets[0]
        if t.alias[t.typed] == ch:
            t.typed += 1
            t.refresh_alias()
            if t.typed >= len(t.alias):
                self.complete_target(t)
            else:
                self.sounds.play("key")
        else:
            self.typo(t)

    # ---- scoring ----
    def _bump_run_stat(self, alias, hit):
        rec = self.run_stats.setdefault(alias, [0, 0])
        rec[0 if hit else 1] += 1

    def multiplier(self):
        return 1.0 + 0.5 * min(self.combo // 10, 6)   # x1 .. x4

    def complete_target(self, t):
        dx = abs(t.center() - HIT_X)
        window = self.diff["window"]
        if dx <= PERFECT_PX * window:
            judge, base = "PERFECT", SCORE_PERFECT
        elif dx <= GOOD_PX * window:
            judge, base = "GOOD", SCORE_GOOD
        else:
            judge, base = "OK", SCORE_OK
        points = int(base * self.multiplier() * self.diff["score"])
        self.score += points
        self.hits += 1
        self.combo += 1
        self.max_combo = max(self.max_combo, self.combo)
        self._bump_run_stat(t.alias, True)
        self.last_alias = t.alias

        self.field.Children.Remove(t.ui)
        self.targets.remove(t)
        if self.targets:
            self.targets[0].set_current(True)

        color = JUDGE_STYLE[judge]
        self.burst(t.center(), self.lane_y() + TARGET_H / 2.0, color,
                   12 if judge == "PERFECT" else 8)
        self.float_text(u"+{0}  {1}".format(points, judge), color,
                        t.center(), self.lane_y() - 14)
        self.sounds.play("perfect" if judge == "PERFECT" else "hit")
        self.combo_pop = 1.0
        if self.combo >= 25:
            self.shake_t = 0.15
            self.shake_amp = min(6.0, 2.0 + self.combo / 25.0)
        if self.combo and self.combo % 10 == 0:
            self.sounds.play("combo")
            self.flash_accent.Opacity = 0.18
        self.refresh_hud()

    def typo(self, t):
        t.typed = 0
        t.refresh_alias()
        self.register_miss(t.alias, t.center(), "typo")

    def timeout(self, t):
        self.field.Children.Remove(t.ui)
        self.targets.remove(t)
        if self.targets:
            self.targets[0].set_current(True)
        self.register_miss(t.alias, max(HIT_X, 40.0), "timeout")

    def register_miss(self, alias, x, kind):
        self.misses += 1
        self._bump_run_stat(alias, False)
        had_combo = self.combo
        self.combo = 0
        self.combo_pop = 1.0
        self.flash_red.Opacity = 0.22
        self.sounds.play("miss")
        self.float_text(u"MISS  ({0})".format(alias), JUDGE_STYLE["MISS"],
                        x, self.lane_y() - 14)
        if had_combo >= 10:
            self.burst(x, self.lane_y() + TARGET_H / 2.0, "#FF8090A8", 14)
        self.refresh_hud()

    def accuracy_text(self):
        total = self.hits + self.misses
        if not total:
            return "--"
        return u"{0:.0f}%".format(100.0 * self.hits / total)

    def refresh_hud(self):
        self.acc_label.Text = self.accuracy_text()
        self.combo_label.Text = u"{0}x".format(self.combo)
        if self.combo >= 50:
            col = "#FFFF5252"
        elif self.combo >= 25:
            col = "#FFFFB74D"
        elif self.combo >= 10:
            col = "#FF59B7FF"
        else:
            col = "#FFE8EEF6"
        self.combo_label.Foreground = _brush(col)

    # ---- spawning / weighting ----
    def pick_item(self):
        weights = []
        total = 0.0
        hist = self.stats.get("aliases", {})
        for item in self.pool:
            alias = item["alias"]
            h = hist.get(alias, {})
            hist_rate = ((h.get("miss", 0) + 1.0) /
                         (h.get("miss", 0) + h.get("hit", 0) + 2.0))
            run = self.run_stats.get(alias, [0, 0])
            run_rate = (run[1] + 1.0) / (run[0] + run[1] + 2.0)
            w = 0.6 + 2.5 * hist_rate + 1.5 * run_rate
            if alias == self.last_alias:
                w *= 0.15
            if any(t.alias == alias for t in self.targets):
                w *= 0.05
            weights.append(w)
            total += w
        r = self._rand.random() * total
        for item, w in zip(self.pool, weights):
            r -= w
            if r <= 0:
                return item
        return self.pool[-1]

    def spawn_target(self):
        if len(self.targets) >= MAX_TARGETS:
            return
        t = Target(self.pick_item(), self.fw + 40.0)
        Canvas.SetTop(t.ui, self.lane_y())
        Canvas.SetLeft(t.ui, t.x)
        self.field.Children.Add(t.ui)
        self.targets.append(t)
        if len(self.targets) == 1:
            t.set_current(True)

    def speed(self):
        d = self.diff
        return min(MAX_SPEED * d["speed"],
                   BASE_SPEED * d["speed"] * (1.06 ** (self.elapsed / d["ramp"])))

    def spawn_interval(self):
        d = self.diff
        return max(MIN_SPAWN * d["spawn"], 0.55,
                   BASE_SPAWN * d["spawn"] * (0.94 ** (self.elapsed / d["ramp"])))

    # ---- juice helpers ----
    def burst(self, x, y, color, n):
        if len(self.particles) > 90:
            return
        br = _brush(color)
        for _ in range(n):
            el = Ellipse()
            el.Width = el.Height = self._rand.uniform(4, 7)
            el.Fill = br
            self.field.Children.Add(el)
            ang = self._rand.uniform(0, 2 * math.pi)
            spd = self._rand.uniform(60, 260)
            self.particles.append({
                "el": el, "x": x, "y": y,
                "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd - 60,
                "life": 0.6, "total": 0.6})

    def float_text(self, text, color, x, y):
        if len(self.floats) > 12:
            return
        tb = TextBlock()
        tb.Text = text
        tb.Foreground = _brush(color)
        tb.FontSize = 18.0
        tb.FontWeight = FontWeights.Black
        self.field.Children.Add(tb)
        Canvas.SetLeft(tb, max(6.0, x - 50.0))
        Canvas.SetTop(tb, y)
        self.floats.append({"el": tb, "y": y, "life": 0.8, "total": 0.8})

    # ---- main loop ----
    def on_tick(self, sender, args):
        now = self.sw.Elapsed.TotalSeconds
        dt = min(0.05, now - self.last_t)
        self.last_t = now
        launcher.heartbeat()
        self.poll_sync()
        self.update_header()

        # decaying juice runs in every state
        if self.flash_accent.Opacity > 0:
            self.flash_accent.Opacity = max(
                0.0, self.flash_accent.Opacity - 2.5 * dt)
        if self.flash_red.Opacity > 0:
            self.flash_red.Opacity = max(
                0.0, self.flash_red.Opacity - 3.0 * dt)
        if self.combo_pop > 0:
            self.combo_pop = max(0.0, self.combo_pop - 5.0 * dt)
            s = 1.0 + 0.4 * self.combo_pop
            self.combo_scale.ScaleX = self.combo_scale.ScaleY = s
        if self.shake_t > 0:
            self.shake_t -= dt
            k = max(0.0, self.shake_t / 0.15) * self.shake_amp
            self.field_tt.X = self._rand.uniform(-k, k)
            self.field_tt.Y = self._rand.uniform(-k, k)
        else:
            self.field_tt.X = self.field_tt.Y = 0.0

        self.update_particles(dt)

        if self.state != "PLAYING" or self.paused:
            return

        self.elapsed += dt
        if self.duration is not None and self.elapsed >= self.duration:
            self.end_run("timer")
            return

        # score count-up
        self.disp_score += (self.score - self.disp_score) * min(1.0, dt * 8)
        if abs(self.score - self.disp_score) < 1:
            self.disp_score = float(self.score)
        self.score_label.Text = u"{0}".format(int(round(self.disp_score)))

        # spawn + move
        self.next_spawn -= dt
        if self.next_spawn <= 0:
            self.spawn_target()
            self.next_spawn = self.spawn_interval() * self._rand.uniform(0.85, 1.15)
        spd = self.speed()
        for t in list(self.targets):
            t.x -= spd * dt
            Canvas.SetLeft(t.ui, t.x)
            if t.center() < HIT_X - MISS_PX:
                self.timeout(t)

    def update_particles(self, dt):
        for p in list(self.particles):
            p["life"] -= dt
            if p["life"] <= 0:
                self.field.Children.Remove(p["el"])
                self.particles.remove(p)
                continue
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vy"] += 380 * dt
            p["el"].Opacity = p["life"] / p["total"]
            Canvas.SetLeft(p["el"], p["x"])
            Canvas.SetTop(p["el"], p["y"])
        for f in list(self.floats):
            f["life"] -= dt
            if f["life"] <= 0:
                self.field.Children.Remove(f["el"])
                self.floats.remove(f)
                continue
            f["y"] -= 45 * dt
            f["el"].Opacity = f["life"] / f["total"]
            Canvas.SetTop(f["el"], f["y"])

    # ---- sync state ----
    def poll_sync(self):
        if self.mode != "sync" or self.sync_done:
            return
        if launcher.done_seq() >= self.sync_seq:
            self.sync_done = True
            self.sync_label.Text = "Sync complete"
            self.sync_label.Foreground = _brush("#FFAED581")
            self.sync_bar.IsIndeterminate = False
            self.sync_bar.Value = 100
            if self.state == "PLAYING":
                self.end_run("sync")
            elif self.state == "READY":
                # sync finished before the player started (a ~2 s sync):
                # offer practice instead of erroring
                self.mode = "practice"
                self.ready_sub.Text = ("Sync already finished - quick "
                                       "practice run instead?")
                self.duration_panel.Visibility = Visibility.Visible
                self.ready_hint.Text = "Keys 1-4 pick a duration."

    def update_header(self):
        if self.mode == "practice" and self.state == "PLAYING":
            if self.duration:
                left = max(0.0, self.duration - self.elapsed)
                self.clock_label.Text = _fmt_time(left)
                self.sync_bar.IsIndeterminate = False
                self.sync_bar.Value = 100.0 * (1.0 - left / self.duration)
            else:
                self.clock_label.Text = _fmt_time(self.elapsed)
                self.sync_bar.IsIndeterminate = True
        else:
            self.clock_label.Text = _fmt_time(self.sw.Elapsed.TotalSeconds)

    def show(self):
        self.window.Show()
        Dispatcher.Run()


def run_game(cfg):
    """Entry point, called on the dedicated STA game thread."""
    launcher.log("game window opening ({0} mode)".format(cfg["mode"]))
    Game(cfg).show()
    launcher.log("game window closed")
