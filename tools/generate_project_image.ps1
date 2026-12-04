param(
    [string]$OutputPath = (
        Join-Path $PSScriptRoot '..\assets\diffusionledger-cover.png'
    )
)

Add-Type -AssemblyName System.Drawing

function New-RoundedRectanglePath {
    param(
        [float]$X,
        [float]$Y,
        [float]$Width,
        [float]$Height,
        [float]$Radius
    )

    $diameter = $Radius * 2
    $path = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $path.AddArc($X, $Y, $diameter, $diameter, 180, 90)
    $path.AddArc(
        $X + $Width - $diameter,
        $Y,
        $diameter,
        $diameter,
        270,
        90
    )
    $path.AddArc(
        $X + $Width - $diameter,
        $Y + $Height - $diameter,
        $diameter,
        $diameter,
        0,
        90
    )
    $path.AddArc(
        $X,
        $Y + $Height - $diameter,
        $diameter,
        $diameter,
        90,
        90
    )
    $path.CloseFigure()
    return $path
}

function Draw-CentredText {
    param(
        [System.Drawing.Graphics]$Graphics,
        [string]$Text,
        [System.Drawing.Font]$Font,
        [System.Drawing.Brush]$Brush,
        [System.Drawing.RectangleF]$Bounds
    )

    $format = [System.Drawing.StringFormat]::new()
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $Graphics.DrawString($Text, $Font, $Brush, $Bounds, $format)
    $format.Dispose()
}

$outputDirectory = Split-Path -Parent $OutputPath
[System.IO.Directory]::CreateDirectory($outputDirectory) | Out-Null

$width = 1600
$height = 900
$bitmap = [System.Drawing.Bitmap]::new($width, $height)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)

try {
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.TextRenderingHint = (
        [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    )

    $canvas = [System.Drawing.Rectangle]::new(0, 0, $width, $height)
    $background = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        $canvas,
        [System.Drawing.ColorTranslator]::FromHtml('#07182E'),
        [System.Drawing.ColorTranslator]::FromHtml('#0E4674'),
        18
    )
    $graphics.FillRectangle($background, $canvas)
    $background.Dispose()

    $accentBrush = [System.Drawing.SolidBrush]::new(
        [System.Drawing.ColorTranslator]::FromHtml('#54D6C6')
    )
    $whiteBrush = [System.Drawing.SolidBrush]::new(
        [System.Drawing.Color]::White
    )
    $mutedBrush = [System.Drawing.SolidBrush]::new(
        [System.Drawing.ColorTranslator]::FromHtml('#C9DCEE')
    )
    $darkBrush = [System.Drawing.SolidBrush]::new(
        [System.Drawing.ColorTranslator]::FromHtml('#0A2038')
    )
    $cardBrush = [System.Drawing.SolidBrush]::new(
        [System.Drawing.Color]::FromArgb(225, 239, 248, 255)
    )
    $cardBorderPen = [System.Drawing.Pen]::new(
        [System.Drawing.ColorTranslator]::FromHtml('#8EC5E8'),
        2
    )
    $accentPen = [System.Drawing.Pen]::new(
        [System.Drawing.ColorTranslator]::FromHtml('#54D6C6'),
        5
    )

    $labelFont = [System.Drawing.Font]::new(
        'Segoe UI Semibold',
        22,
        [System.Drawing.FontStyle]::Bold,
        [System.Drawing.GraphicsUnit]::Pixel
    )
    $titleFont = [System.Drawing.Font]::new(
        'Segoe UI Semibold',
        82,
        [System.Drawing.FontStyle]::Bold,
        [System.Drawing.GraphicsUnit]::Pixel
    )
    $subtitleFont = [System.Drawing.Font]::new(
        'Segoe UI',
        34,
        [System.Drawing.FontStyle]::Regular,
        [System.Drawing.GraphicsUnit]::Pixel
    )
    $cardTitleFont = [System.Drawing.Font]::new(
        'Segoe UI Semibold',
        27,
        [System.Drawing.FontStyle]::Bold,
        [System.Drawing.GraphicsUnit]::Pixel
    )
    $cardBodyFont = [System.Drawing.Font]::new(
        'Segoe UI',
        20,
        [System.Drawing.FontStyle]::Regular,
        [System.Drawing.GraphicsUnit]::Pixel
    )
    $badgeFont = [System.Drawing.Font]::new(
        'Segoe UI Semibold',
        18,
        [System.Drawing.FontStyle]::Bold,
        [System.Drawing.GraphicsUnit]::Pixel
    )

    $graphics.FillRectangle($accentBrush, 80, 62, 120, 8)
    $graphics.DrawString(
        'Asterward Diffusion Ledger',
        $titleFont,
        $whiteBrush,
        72,
        130
    )
    $graphics.DrawString(
        'Evidence before enterprise AI expansion',
        $subtitleFont,
        $mutedBrush,
        80,
        245
    )

    $cards = @(
        @{
            X = 80
            Title = 'Aggregate inputs'
            Body = "Usage and cycle time`nNo prompt content"
        },
        @{
            X = 455
            Title = 'Privacy gate'
            Body = "Minimum cohort ten`nNo individual scoring"
        },
        @{
            X = 830
            Title = 'Evidence grade'
            Body = "Trends and confounders`nNo causal claims"
        },
        @{
            X = 1205
            Title = 'Human review'
            Body = "Finance recommendation`nDigest bound decision"
        }
    )

    foreach ($card in $cards) {
        $path = New-RoundedRectanglePath `
            -X $card.X `
            -Y 390 `
            -Width 315 `
            -Height 205 `
            -Radius 24
        $graphics.FillPath($cardBrush, $path)
        $graphics.DrawPath($cardBorderPen, $path)
        Draw-CentredText `
            -Graphics $graphics `
            -Text $card.Title `
            -Font $cardTitleFont `
            -Brush $darkBrush `
            -Bounds ([System.Drawing.RectangleF]::new(
                $card.X + 20,
                420,
                275,
                55
            ))
        Draw-CentredText `
            -Graphics $graphics `
            -Text $card.Body `
            -Font $cardBodyFont `
            -Brush $darkBrush `
            -Bounds ([System.Drawing.RectangleF]::new(
                $card.X + 20,
                480,
                275,
                85
            ))
        $path.Dispose()
    }

    foreach ($startX in @(395, 770, 1145)) {
        $graphics.DrawLine($accentPen, $startX, 492, $startX + 42, 492)
        $arrow = @(
            [System.Drawing.PointF]::new($startX + 42, 482),
            [System.Drawing.PointF]::new($startX + 62, 492),
            [System.Drawing.PointF]::new($startX + 42, 502)
        )
        $graphics.FillPolygon($accentBrush, $arrow)
    }

    $badges = @(
        @{ X = 80; Width = 260; Text = 'Synthetic aggregate data' },
        @{ X = 365; Width = 225; Text = 'Confidence graded' },
        @{ X = 615; Width = 210; Text = 'Human approval' },
        @{ X = 850; Width = 225; Text = 'Integrity verified' },
        @{ X = 1100; Width = 310; Text = 'Runs locally without secrets' }
    )

    foreach ($badge in $badges) {
        $path = New-RoundedRectanglePath `
            -X $badge.X `
            -Y 680 `
            -Width $badge.Width `
            -Height 58 `
            -Radius 18
        $badgeBrush = [System.Drawing.SolidBrush]::new(
            [System.Drawing.Color]::FromArgb(38, 255, 255, 255)
        )
        $graphics.FillPath($badgeBrush, $path)
        Draw-CentredText `
            -Graphics $graphics `
            -Text $badge.Text `
            -Font $badgeFont `
            -Brush $whiteBrush `
            -Bounds ([System.Drawing.RectangleF]::new(
                $badge.X + 8,
                689,
                $badge.Width - 16,
                40
            ))
        $badgeBrush.Dispose()
        $path.Dispose()
    }

    $graphics.DrawString(
        'Trustworthy evidence. Explicit limits. Accountable decisions.',
        $subtitleFont,
        $whiteBrush,
        80,
        790
    )

    $bitmap.Save(
        $OutputPath,
        [System.Drawing.Imaging.ImageFormat]::Png
    )
}
finally {
    $labelFont.Dispose()
    $titleFont.Dispose()
    $subtitleFont.Dispose()
    $cardTitleFont.Dispose()
    $cardBodyFont.Dispose()
    $badgeFont.Dispose()
    $accentBrush.Dispose()
    $whiteBrush.Dispose()
    $mutedBrush.Dispose()
    $darkBrush.Dispose()
    $cardBrush.Dispose()
    $cardBorderPen.Dispose()
    $accentPen.Dispose()
    $graphics.Dispose()
    $bitmap.Dispose()
}

Write-Output $OutputPath
