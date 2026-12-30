/* Lucky IPM experiment. Nominal edge separation ~38 px on a straight.
 * Keep measured edges and loss flags intact. Only bridge a wide opening
 * when a continuous normal-width lane is visible on its far side. */
static int reliable_pair(int row)
{
    int width = (int)r_line_x[row] - l_line_x[row];
    return l_search_flag[row] && r_search_flag[row] && width >= 30 && width <= 48;
}

static void repair_wide_gap(void)
{
    if (type2 || road_type.banmaxian || road_type.LeftCirque || road_type.RightCirque)
        return;
    const int bottom = MT9V03X_H - 1;
    /* A shrinking lane clipped by the image border is a bend. A second
     * road visible beyond it must not replace the near steering target. */
    int narrow=0;
    for (int y=88; y<=100; y+=2)
        narrow += (int)r_line_x[y] - l_line_x[y] < 33;
    if (narrow >= 3) return;
    int near = bottom - 8;
    while (near > search_line_end + 16 && (int)r_line_x[near] - l_line_x[near] < 54)
        --near;
    if (near <= search_line_end + 16) return;
    int far = near;
    while (far > search_line_end + 8 && !reliable_pair(far)) --far;
    if (near - far < 7 || far <= search_line_end + 8) return;
    for (int i = far; i > far - 8; --i)
        if (!reliable_pair(i) || int_abs((int)m_line_x[i] - m_line_x[i-1]) > 2) return;
    int center = m_line_x[far];
    int delta = center - m_line_x[far-8];
    if (int_abs(delta) > 4) return;
    while (near < bottom - 7 && !reliable_pair(near)) ++near;
    int anchor = reliable_pair(near) ? m_line_x[near] : center + (near-far)*delta/8;
    if (anchor < 1 || anchor >= MT9V03X_W-1 || int_abs(anchor-center)*2 > near-far) return;
    for (int i = far+1; i <= near; ++i)
        m_line_x[i] = (uint8)(center + (anchor-center)*(i-far)/(near-far));
}
